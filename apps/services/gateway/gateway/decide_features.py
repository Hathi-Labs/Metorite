"""The ``decide`` mode registry, and the one shadow helper (WS-17 EM-T5, CP-13e).

Spec: ``project-docs/specs/email_app_master_plan.md`` §10.4.4 and §10.4.8
(EM-T5b-1), the four adoption rules in
``project-docs/specs/customer_console.md`` §6A.14, and its "Question
conventions" table.

Each feature that may ask ``acb_llm.decide`` has ONE mode here: ``off``,
``shadow`` or ``on``. Every default is ``off``. Two settings override it:

- ``decide_feature_modes`` holds ``feature=mode`` pairs, with a comma between
  pairs.
- ``decide_feature_orgs`` lists the organization ids that may run a mode
  other than ``off``. An empty list allows no organization, and ``*`` allows
  every organization (EM-T5b-2, owner decision (b) of 2026-10-02).

🔴 **``on`` is accepted for the five email features**: the four triage
features (EM-T5b-2 in full, 2026-10-02, after the narrowed slice opened it
for ``email.rule_match`` only), and the Insights screen
``email.insights_screen`` (EM-T14b-0, 2026-10-07). In ``on`` the ``decide``
answer DECIDES (:func:`ask`), and the old LLM call is not made. With no answer the email stays undecided (D-EM-8). For a
feature outside :data:`ON_FEATURES` ``on`` resolves to ``off`` and logs
``decide.mode_refused``. So does an unknown feature or an unknown mode.

EM-T5b-1 (2026-10-02): ``email.rule_pick`` is now ``email.rule_match``, which
covers both the one-rule mode and the multi-rule mode. A ``build`` may return
a LIST of requests. :func:`shadow` runs them at the same time inside the one
bound, and merges the answers by question id. One failed request means no
decision for that email.

🔴 **In ``shadow``, the feature ALWAYS acts on the old answer.** :func:`shadow`
runs the old LLM call and ``decide`` at the same time, logs both answers, and
returns the old one. (In ``on``, :func:`ask` decides, and no LLM call runs.) ``decide`` has a 5-second bound, so a slow ``decide`` cannot delay
the old answer by more than that. No error from ``decide`` stops triage.

⚠️ **When the mode is ``off``, the helper awaits the old call and does
nothing else.** It builds no question, imports no part of ``acb_llm`` and
makes no call.

⚠️ **The identity comes from the run context** (``acb_llm.routed.
run_attribution``), never from mail or from a request. ``job_member_scope``
binds the mailbox owner for the email jobs.

⚠️ **The log lines carry no tenant text.** They hold the feature, the account
id, the message id, option keys or booleans, numbers and each ``request_id``.
They hold no subject, body, sender, reason or rule name.

H-44's feature-to-tier registry absorbs this registry when H-44 is built. It
holds a mode and no tier, so it is not a second vocabulary.

WS-58 MD-6a-1 (``project-docs/specs/my_day_feed.md`` §10.6 and §10.9)
widens the helpers for My Day, and copies none of them:

- The eight ``my_day.*`` features are in this registry
  (:data:`MY_DAY_FEATURES`), each ``off`` by default. ``on`` resolves to
  ``off`` for them until MD-6b. For a ``my_day.`` feature, :func:`mode_for`
  reads ``my_day_decide_orgs`` and not ``decide_feature_orgs``.
- :func:`ask` and :func:`shadow` take one map of log ids (``ids``) and a
  ``module_slug``. The email keywords work as before.
- :func:`shadow` takes ``features``, the features of a packed request. It
  asks when one of them is in ``shadow``. A ``compare`` may give a list, and
  each item logs its own ``decide.shadow`` line. ``record`` gets the list.
- :func:`shadow` honours the cool-down, as :func:`ask` does.
- :func:`compare_score` compares a score answer with the old-path level.
- A ``my_day.`` call starts the shared cool-down on a 402 only. A 403 from
  My Day names My Day's grant, so it must not pause email for the org.

With none of the new arguments, each helper behaves as before, byte for
byte, with ONE intended exception: :func:`shadow` now asks nothing while
the organization is in its cool-down (``my_day_feed.md`` §10.9 item 4).
Before, an email feature in ``shadow`` went on calling after a 402. The
email suites are the fence for the rest.

WS-53 CRM-Q26 (``project-docs/specs/crm_platform.md`` §18.11.2) adds the
CRM's one feature, and copies no helper:

- ``crm.note_labels`` is in :data:`CRM_FEATURES`, :data:`REGISTERED` and
  :data:`ON_FEATURES`, and ``off`` by default. It is not in
  :data:`FEATURES`, because that tuple is the email set.
- For a ``crm.`` feature, :func:`mode_for` reads ``crm_decide_orgs`` and not
  ``decide_feature_orgs``, so a mode change never starts every CRM org.
- A ``crm.`` call starts the shared cool-down on a 402 only, as My Day does.
  The labels have no old path, so the step calls :func:`ask` in ``shadow``
  and in ``on`` (``gateway/crm_sync/note_labels.py``).
- WS-53 CRM-Q20-1 (§18.9.6) adds ``crm.map_role``, ``crm.map_target`` and
  ``crm.map_stage`` to the same three tuples. The mapping pipeline
  (``gateway/crm_sync/map_pipeline.py``) calls :func:`mode_for` for each
  feature first, because :func:`ask` does not check the mode.
- WS-53 CRM-Q31-3 (§18.13.4) adds ``crm.map_catalogue`` to the same three
  tuples. It starts ``off``, and a mode other than ``off`` is an owner flip.

DEC-1 (Metorite task 2306, owner rule of 2026-11-01) fixes the seam for the
apps that came after email:

- **One table.** :data:`FEATURE_TABLE` holds every feature with its group, its
  question type and whether ``on`` is legal. :data:`REGISTERED`,
  :data:`ON_FEATURES` and the group tuples read it. A new feature is ONE entry.
  :data:`PREFIXES` holds what a prefix decides: the org flag, the app that
  the call bills and the cool-down rule.
- **The ``projects.`` prefix.** A ``projects.`` feature reads
  ``projects_decide_orgs`` (default empty, so no org), bills ``projects`` and
  starts the cool-down on a 402 only. ``projects.align`` is the first
  (``project_alignment.md`` §6).
- **``ask`` reads the mode.** An ``off`` feature makes no call and returns
  None, so the caller's fallback serves. Every caller already checked
  :func:`mode_for`. ``shadow`` runs beside the old path in :func:`shadow`.
- **A long list of questions.** :func:`chunk_requests` cuts it into requests
  of :data:`QUESTION_LIMIT`. They run at the same time, each with the full
  state, and the answers come back in order.
- **The cool-down logic is shared, the areas are not.** ``acb_llm.decide_policy``
  holds it, because a skill may not import this module. Email, My Day and CRM
  keep ONE table, as before DEC-1. ``projects.`` has its own, and a 402 is the
  only verdict that starts it. So a Projects verdict never pauses email, My
  Day or CRM, and theirs never pause Projects. The typed choices of a skill
  (``acb_skills.decide_tools.ask_typed``) use the ``projects.`` area. The
  general System-1 ``decide`` tool starts no cool-down.

WS-SEM SEM-13b (``project-docs/specs/semantic_model.md`` §10.7) adds the
``connection.`` prefix and its one feature, ``connection.map_model``. It reads
``connection_model_orgs``, bills ``integrations`` and starts the cool-down on
a 402 only. It adds no flag. SEM-20b (§10.13) adds ``connection.map_types``,
the map of a source to the closed list of types, under the same prefix.

WN-5 (Metorite task 7156, ``email_app_master_plan.md`` §28) adds
``email.notify`` and the :class:`Rider`: a second feature puts its questions on
the request that :func:`ask` sends anyway. The host answer never depends on it.
With no rider, :func:`ask` is as before.

Fences: ``tests/unit/test_decide_seam.py``,
``tests/unit/test_email_decide_shadow.py``,
``tests/unit/test_email_decide_questions.py`` and
``tests/unit/test_feed_decide.py``.
"""
from __future__ import annotations

import asyncio
import functools
import math
import time
from collections.abc import Awaitable, Callable, Collection, Mapping, Sequence
from contextvars import ContextVar
from dataclasses import dataclass, field, replace
from types import MappingProxyType
from typing import Any

from acb_common import automation_agent_scope, get_logger, get_settings
from acb_llm import decide_policy as _policy

from gateway.db import current_tenant

__all__ = [
    "ALL_ORGS",
    "CHOICE_OPTION_LIMIT",
    "CHOICE_TEXT_BUDGET",
    "CONNECTION_FEATURES",
    "CONNECTION_PREFIX",
    "CORRECTIONS_CLIP",
    "CRITERION_CLIP",
    "CRM_FEATURES",
    "CRM_PREFIX",
    "DAY_PLAN_FEATURES",
    "DEFAULT_MODES",
    "FEATURES",
    "FEATURE_TABLE",
    "MODES",
    "MY_DAY_FEATURES",
    "MY_DAY_PREFIX",
    "ON_BOUND_S",
    "ON_FEATURES",
    "PREFIXES",
    "PROJECTS_FEATURES",
    "PROJECTS_PREFIX",
    "QUESTION_LIMIT",
    "REGISTERED",
    "SHADOW_BOUND_S",
    "Comparison",
    "Feature",
    "Prefix",
    "Rider",
    "ask",
    "chunk_requests",
    "clip",
    "clip_choice",
    "clip_fact",
    "compare_boolean",
    "compare_choice",
    "compare_score",
    "configured_on",
    "cooling",
    "instructions",
    "last_no_answer",
    "mode_for",
    "module_of",
    "org_listed",
    "prefix_of",
    "rider_kw",
    "score_level",
    "shadow",
    "top_margin",
]

_log = get_logger("gateway.decide_features")

# ── The feature table (DEC-1) ───────────────────────────────────────────────
#
# ONE table holds every feature. A new feature is ONE entry here, and
# ``REGISTERED``, ``ON_FEATURES`` and the group tuples below all read it. The
# prefix of a name decides its org flag, its bill and its cool-down
# (:data:`PREFIXES`).


@dataclass(frozen=True)
class Feature:
    """One entry of the registry.

    - ``name``: ``<prefix>.<step>``, for example ``email.rule_match``.
    - ``group``: the tuple that the name joins (:data:`FEATURES`,
      :data:`MY_DAY_FEATURES`, :data:`DAY_PLAN_FEATURES`,
      :data:`CRM_FEATURES` or :data:`PROJECTS_FEATURES`). The groups exist
      because suites pin some of them.
    - ``qtype``: the question type the step asks: ``boolean``, ``choice``,
      ``score`` or ``mixed``. It documents the step and names no limit.
    - ``on``: whether ``on`` is legal. ``on`` for a feature that sets it to
      False resolves to ``off`` and logs ``decide.mode_refused``.
    """

    name: str
    group: str
    qtype: str
    on: bool = False


@dataclass(frozen=True)
class Prefix:
    """What a feature prefix decides (:data:`PREFIXES`).

    ``orgs_setting`` is the ``Settings`` field that lists the organizations.
    ``module_slug`` is the app that :func:`ask` and :func:`shadow` bill when
    the caller names none. ``only_402`` is True when a 403 must not pause the
    other apps of the org: that 403 can name the app's own grant.

    ``fold`` (SEM-13b) is True when the org list shares a reader that trims
    and lower-cases each entry and the org (:func:`org_listed`). Only
    ``connection.`` sets it, because ``connection_model_orgs`` has a second
    reader with that rule. Each other prefix matches exactly, as before.
    """

    prefix: str
    orgs_setting: str
    module_slug: str | None
    only_402: bool
    fold: bool = False


#: Every feature, email first. ⚠️ ``email.rule_pick`` is not here. EM-T5b-1
#: renamed it ``email.rule_match``, and the old name is unknown, so it
#: resolves to ``off`` and logs ``decide.mode_refused``.
#:
#: WS-17 EM-T14b-0 (§13.9.2) adds ``email.insights_screen``, stage 1 of
#: Insights (D-EM-43). It is not a triage site. It asks in ``on`` only, and
#: never in ``shadow`` (``routes/email/automation/insights_screen.py``).
#: ⚠️ EM-T5b-3 takes the triage features out of the email group. It must keep
#: the entry of ``email.insights_screen`` (§13.9.2 item 4), because the screen
#: has no old path.
#:
#: The eight ``my_day.`` feed features (WS-58 MD-6a-1, ``my_day_feed.md``
#: §10.3) are not ``on``-legal until MD-6b. ``my_day.day_plan`` (task 1338) is
#: not in the feed group, because ``test_feed_decide.py`` pins that tuple. It
#: is ``on``-legal, because the old LLM call answers whenever decide gives no
#: answer. The ``crm.`` steps have no old path, so ``on`` is legal (WS-53
#: CRM-Q26, Q20-1 and Q31-3). ``projects.align`` (DEC-1,
#: ``project_alignment.md`` §6) has none either.
FEATURE_TABLE: tuple[Feature, ...] = (
    Feature("email.cold_check", "email", "boolean", on=True),
    Feature("email.sender_pin", "email", "boolean", on=True),
    Feature("email.thread_status", "email", "choice", on=True),
    Feature("email.rule_match", "email", "mixed", on=True),
    Feature("email.insights_screen", "email", "boolean", on=True),
    # WN-5 (task 7156): must the owner know now (`automation/notify_flag.py`).
    # It has no old path, so it never calls `shadow`. In `shadow` and in `on` it
    # asks and stores the answer.
    Feature("email.notify", "email", "mixed", on=True),
    Feature("my_day.triage", "my_day_feed", "choice"),
    Feature("my_day.weight", "my_day_feed", "score"),
    Feature("my_day.reason", "my_day_feed", "choice"),
    Feature("my_day.next_act", "my_day_feed", "choice"),
    Feature("my_day.slot", "my_day_feed", "choice"),
    Feature("my_day.resurface", "my_day_feed", "boolean"),
    Feature("my_day.compose", "my_day_feed", "boolean"),
    Feature("my_day.nudge", "my_day_feed", "boolean"),
    Feature("my_day.day_plan", "day_plan", "score", on=True),
    Feature("crm.note_labels", "crm", "mixed", on=True),
    Feature("crm.map_role", "crm", "choice", on=True),
    Feature("crm.map_target", "crm", "choice", on=True),
    Feature("crm.map_stage", "crm", "choice", on=True),
    Feature("crm.map_catalogue", "crm", "choice", on=True),
    # CRX 2b (task 6056): "Suggest groups" of the values of a field
    # (`routes/crm/value_groups.py`). It has no old path, so `on` is legal. It
    # starts `off`, and a mode other than `off` is an owner flip.
    Feature("crm.value_groups", "crm", "choice", on=True),
    Feature("projects.align", "projects", "choice", on=True),
    # DEC-2a: the three yes/no steps of Tasks AI. Each has an old LLM call that
    # stays the fallback, so `on` is legal (`routes/tasks/projects_decide.py`).
    Feature("projects.vague_title", "projects", "boolean", on=True),
    Feature("projects.atomize_dedup", "projects", "boolean", on=True),
    Feature("projects.commitment", "projects", "boolean", on=True),
    # DEC-2b: the four pick steps of Tasks AI. Each has an old LLM call that
    # stays the fallback, so `on` is legal (`routes/tasks/projects_decide.py`).
    Feature("projects.parent_step", "projects", "choice", on=True),
    Feature("projects.enrich", "projects", "mixed", on=True),
    Feature("projects.delegate_pick", "projects", "choice", on=True),
    Feature("projects.propose_picks", "projects", "choice", on=True),
    # WS-SF SF-3 (`software_factory.md` §3.3): the triage verdict of an intake
    # item (`gateway/align/verdict.py`). It has no old path, so `on` is legal.
    # No caller yet, so it is dark. It reads `projects_decide_orgs`.
    Feature("projects.triage_verdict", "projects", "choice", on=True),
    # WS-SEM SEM-13b (`semantic_model.md` §10.7): step 3 of the profiler of a
    # connection. It has no old path, so `on` is legal. It starts `off`, and a
    # mode other than `off` is an owner flip.
    Feature("connection.map_model", "connection", "choice", on=True),
    # WS-SEM SEM-20b (`semantic_model.md` §10.13): the map of a source to the
    # closed list of types. It has no old path, so `on` is legal. It starts
    # `off`, and a mode other than `off` is an owner flip after SEM-20e.
    Feature("connection.map_types", "connection", "choice", on=True),
)


def _group(name: str) -> tuple[str, ...]:
    return tuple(f.name for f in FEATURE_TABLE if f.group == name)


#: The email features, in the order of the spec (§10.4.4 item 9).
FEATURES: tuple[str, ...] = _group("email")

#: The three modes.
MODES: tuple[str, ...] = ("off", "shadow", "on")

#: The features that may run ``on``. ``on`` for any other feature resolves to
#: ``off`` and logs ``decide.mode_refused``.
ON_FEATURES: frozenset[str] = frozenset(f.name for f in FEATURE_TABLE if f.on)

#: WS-58 MD-6a-1: the eight My Day features (``my_day_feed.md`` §10.3), in
#: the order of that table. They are not in :data:`FEATURES`, because that
#: tuple is the email set. The startup check (:func:`configured_on`), the
#: AI-call names and the email suites read it as such.
MY_DAY_FEATURES: tuple[str, ...] = _group("my_day_feed")

#: Task 1338: the day plan of "Rebuild my day" (``routes/tasks/
#: calendar_decide.py``). It is a ``my_day.`` feature, so it reads
#: ``my_day_decide_orgs``, but it is not in :data:`MY_DAY_FEATURES`.
DAY_PLAN_FEATURES: tuple[str, ...] = _group("day_plan")

#: WS-53 CRM-Q26: the CRM features (``crm_platform.md`` §18.11.2 item 1).
#: They are not in :data:`FEATURES`, which is the email set: two email suites
#: pin it, and the email start-up check :func:`configured_on` reads it.
CRM_FEATURES: tuple[str, ...] = _group("crm")

#: DEC-1: the Projects features. They read ``projects_decide_orgs`` and bill
#: ``projects``.
PROJECTS_FEATURES: tuple[str, ...] = _group("projects")

#: WS-SEM SEM-13b: the features of the profiler of a connection. They read
#: ``connection_model_orgs`` and bill ``integrations``.
CONNECTION_FEATURES: tuple[str, ...] = _group("connection")

#: A feature with this prefix takes its organization list from
#: ``my_day_decide_orgs`` (``my_day_feed.md`` §10.9 item 5).
MY_DAY_PREFIX = "my_day."

#: A feature with this prefix takes its organization list from
#: ``crm_decide_orgs`` (``crm_platform.md`` §18.11.2 item 2).
CRM_PREFIX = "crm."

#: A feature with this prefix takes its organization list from
#: ``projects_decide_orgs`` (DEC-1).
PROJECTS_PREFIX = "projects."

#: A feature with this prefix takes its organization list from
#: ``connection_model_orgs`` (``CONNECTION_MODEL_ORGS``, ``semantic_model.md``
#: §10.7). It adds no flag of its own.
CONNECTION_PREFIX = "connection."

#: What each non-email prefix decides. A name with no prefix here is an email
#: feature: it reads ``decide_feature_orgs`` and keeps the app of the run
#: context, which is ``email``.
PREFIXES: tuple[Prefix, ...] = (
    Prefix(MY_DAY_PREFIX, "my_day_decide_orgs", "my_day", only_402=True),
    Prefix(CRM_PREFIX, "crm_decide_orgs", "crm", only_402=True),
    Prefix(PROJECTS_PREFIX, "projects_decide_orgs", "projects", only_402=True),
    # SEM-13b: the app is `mcp.OWNING_APP`. A slug is an attribution label of
    # `usage_event`, and it adds no price.
    # `fold`: the list has a second reader, `semantic_model.connection_model_allowed`,
    # and both use the one rule of `org_listed`.
    Prefix(CONNECTION_PREFIX, "connection_model_orgs", "integrations", only_402=True,
           fold=True),
)

#: Every feature of the registry, in table order.
REGISTERED: tuple[str, ...] = tuple(f.name for f in FEATURE_TABLE)

#: The prefixes whose calls start the cool-down on a 402 only: My Day, the CRM
#: and, since DEC-1, Projects.
_402_ONLY_PREFIXES: tuple[str, ...] = tuple(p.prefix for p in PREFIXES if p.only_402)


def prefix_of(feature: str) -> Prefix | None:
    """The :class:`Prefix` of ``feature``, or None for an email feature."""
    return next((p for p in PREFIXES if feature.startswith(p.prefix)), None)


def module_of(feature: str, module_slug: str | None = None) -> str | None:
    """The app that a call of ``feature`` bills.

    The caller's ``module_slug`` wins. Else the prefix names the app
    (``projects.align`` bills ``projects``). An email feature gives None, and
    then the run context's app serves, as before (``email`` in the end).
    """
    if module_slug:
        return module_slug
    prefix = prefix_of(feature)
    return prefix.module_slug if prefix else None


#: The value of ``decide_feature_orgs`` that allows every organization.
ALL_ORGS = "*"

#: Every email feature starts ``off``.
DEFAULT_MODES: Mapping[str, str] = MappingProxyType({f: "off" for f in FEATURES})

#: The default of every registered feature, the My Day features too.
_REGISTRY_DEFAULTS: Mapping[str, str] = MappingProxyType({f: "off" for f in REGISTERED})

#: The bound on the ``decide`` requests of one shadow call, in seconds. Read
#: at call time, so a test may make it short. The default is the spec's 5
#: seconds. All the requests of one call share this one bound.
SHADOW_BOUND_S: float = 5.0

#: The bound on the ``decide`` requests of one ``on`` call, in seconds. The
#: spec names the 10-second client bound (§10.4.8 EM-T5b-2 item 2, and
#: ``console_resolve.decide_on_console``). All the requests of one call share
#: it. Past it, the email stays undecided (D-EM-8).
ON_BOUND_S: float = 10.0

#: After a 402 (no credit) or a 403 (forbidden) verdict, :func:`ask` makes
#: no Router call for the organization for this long (fix round 2). Each
#: email stays undecided with the reason ``cooldown``, and a later cycle asks
#: again. Without it, an outage of credit costs one refused call for each
#: email of each cycle. DEC-1: the state lives in ``acb_llm.decide_policy``,
#: so the typed choices of a skill (``acb_skills.decide_tools.ask_typed``)
#: honour the same cool-down. A skill may not import the gateway.
REFUSAL_COOLDOWN_S: float = _policy.REFUSAL_COOLDOWN_S

#: The verdicts that start a cool-down.
_COOLDOWN_STATUSES = _policy.COOLDOWN_STATUSES

#: The verdicts that start the cool-down from a call whose prefix is in
#: :data:`_402_ONLY_PREFIXES` (WS-58 MD-6a-1 fix round 1). Only a 402: the org
#: has no credit, and every app must wait. A 403 can refuse one app alone, and
#: the cool-down is the whole org's, so it must not pause email's ``on``.
_MY_DAY_COOLDOWN_STATUSES = _policy.ONLY_402

#: Organization id → the monotonic time at which its cool-down ends. The same
#: dict object as ``acb_llm.decide_policy.COOLDOWN_UNTIL``.
_cooldown_until: dict[str, float] = _policy.COOLDOWN_UNTIL


def _now() -> float:
    """The clock of the cool-down. A test may replace it."""
    return time.monotonic()


def _area(feature: str | None) -> str:
    """The cool-down area of ``feature``: its prefix when the policy isolates
    it (``projects.``), else "" (the table that email, My Day and CRM share)."""
    prefix = prefix_of(feature) if feature else None
    return prefix.prefix if prefix and prefix.prefix in _policy.ISOLATED_AREAS else ""


def _cooling(org: Any, feature: str | None = None) -> bool:
    return _policy.cooling(org, at=_now(), area=_area(feature))


def cooling(feature: str | None = None) -> bool:
    """Whether the bound organization is in its cool-down after a refused
    verdict. A caller that spends a counter before it asks reads it first
    (``routes/shell/feed_decide.py``). With no ``feature`` it reads the table
    of email, My Day and CRM. A ``projects.`` feature reads its own."""
    return _cooling(current_tenant(), feature)


def _start_cooldown(ids: Mapping[str, Any], status: int | None,
                    feature: str | None = None) -> None:
    if not _policy.start_cooldown(current_tenant(), at=_now(), area=_area(feature)):
        return
    _log.warning("decide.cooldown_started", **ids, decide_status=status,
                 cooldown_s=int(REFUSAL_COOLDOWN_S))

#: The Console's limit on the options of one choice question
#: (``customer_console/decide.py`` ``MAX_CHOICE_OPTIONS``). A choice over N
#: rules has N + 1 options, so N may not be more than 254.
CHOICE_OPTION_LIMIT = 255

#: The Console's limit on the questions of one request
#: (``customer_console/decide.py`` ``MAX_QUESTIONS``). A longer list goes out
#: as more requests, which run at the same time (§10.4.8 item 7).
QUESTION_LIMIT = 16

#: Each criterion is clipped to this many characters. The Console allows
#: 4000, and the spec clips at 1000 (§10.4.4 item 10).
CRITERION_CLIP = 1000

#: The characters that ALL the options of one choice share. The Console
#: refuses a request when ``state`` plus the longest question passes 32k
#: tokens (128k characters). A choice over 254 rules at 1000 characters each
#: would pass it, so each option gets an equal share of this budget, and
#: never more than :data:`CRITERION_CLIP`.
CHOICE_TEXT_BUDGET = 80_000

#: The user's corrections in an ``instructions`` text are clipped to this
#: many characters (§10.4.8 item 6).
CORRECTIONS_CLIP = 1500

#: The header of the corrections block. The words are the spec's.
_CORRECTIONS_HEADER = "Corrections from the user. They override the guidance:"


def clip(text: str, limit: int = CRITERION_CLIP) -> str:
    """``text`` cut to ``limit`` characters."""
    return text if len(text) <= limit else text[:limit]


#: The characters that JSON gives to each character it escapes. Every other
#: control character becomes ``\\u00XX``, six characters.
_SHORT_ESCAPES = frozenset('"\\\b\f\n\r\t')


def _escaped_length(ch: str) -> int:
    if ch in _SHORT_ESCAPES:
        return 2
    return 6 if ord(ch) < 0x20 else 1


def clip_fact(value: Any, limit: int) -> str:
    """A fact for a ``decide`` state, as text, bounded twice.

    The text keeps ``limit`` characters or fewer, as the old prompt did. Its
    JSON-escaped form also keeps ``2 * limit`` characters or fewer. The
    Console measures a state as the JSON that it receives, where one control
    character takes six characters. So a raw clip alone lets a hostile email
    push a request past the window, and a refused request is a lost decision.
    Ordinary text (newlines and quotes take two) keeps its full raw length.
    A non-text value becomes text, and None becomes "".
    """
    text = value if isinstance(value, str) else ("" if value is None else str(value))
    text = clip(text, limit)
    budget = 2 * limit
    if len(text) * 6 <= budget:
        return text
    used = 0
    for i, ch in enumerate(text):
        used += _escaped_length(ch)
        if used > budget:
            return text[:i]
    return text


def clip_choice(criteria: Mapping[str, str]) -> dict[str, str]:
    """The options of one choice, each clipped to its share of the budget."""
    share = max(1, min(CRITERION_CLIP, CHOICE_TEXT_BUDGET // max(1, len(criteria))))
    return {key: clip(text, share) for key, text in criteria.items()}


def instructions(
    question: str, guidance: Sequence[str], corrections: Sequence[str] = (),
) -> str:
    """One question line, a "Guidance:" block, and the user's corrections.

    The wire takes ``instructions`` as a string (§6A.14 "Question
    conventions"). Each ``guidance`` line carries its own leading ``"- "``.
    The corrections keep the order given, and the caller passes them newest
    first. Their text is clipped to :data:`CORRECTIONS_CLIP` characters.
    """
    parts = [question]
    if guidance:
        parts.append("Guidance:")
        parts.extend(guidance)
    notes = [n.strip() for n in corrections if n and n.strip()]
    if notes:
        parts.append(_CORRECTIONS_HEADER)
        parts.append(clip("\n".join(f"- {n}" for n in notes), CORRECTIONS_CLIP))
    return "\n".join(parts)


def top_margin(probabilities: Mapping[str, float]) -> float | None:
    """The top probability minus the second one, or None with fewer than two."""
    values = sorted((float(v) for v in probabilities.values()), reverse=True)
    if len(values) < 2:
        return None
    return round(values[0] - values[1], 4)


# ── The registry ────────────────────────────────────────────────────────────


@functools.lru_cache(maxsize=32)
def _parse_modes(raw: str) -> Mapping[str, str]:
    """The modes that ``raw`` sets, on top of the defaults.

    Cached on the raw string, so a refused pair logs once for each process
    and each value, not once for each email.
    """
    modes = dict(_REGISTRY_DEFAULTS)
    for pair in raw.split(","):
        pair = pair.strip()
        if not pair:
            continue
        feature, sep, mode = pair.partition("=")
        feature, mode = feature.strip(), mode.strip().lower()
        if not sep or feature not in modes or mode not in MODES:
            _log.warning(
                "decide.mode_refused",
                decide_feature=feature[:80],
                decide_mode=mode[:20],
                decide_reason="unknown",
            )
            if feature in modes:
                # A refused value turns a KNOWN feature off, also after an
                # earlier valid pair for it, exactly as `on` does (item 2).
                modes[feature] = "off"
            continue
        if mode == "on" and feature not in ON_FEATURES:
            # 🔴 `on` only for a feature in ON_FEATURES. Since EM-T5b-2 in
            # full, that set holds every email feature, so no feature of
            # FEATURES reaches this branch today. It stays as the guard for a
            # feature that joins FEATURES without `on`.
            _log.warning(
                "decide.mode_refused",
                decide_feature=feature,
                decide_mode=mode,
                decide_reason="on_refused",
            )
            modes[feature] = "off"
            continue
        modes[feature] = mode
    return MappingProxyType(modes)


def org_listed(raw: str, organization_id: Any) -> bool:
    """The ONE rule of a folded org list (WS-SEM SEM-13b, §10.7).

    The org and each entry of the comma list are trimmed and lower-cased.
    An empty org is never listed. ``*`` lists every org. An empty list lists
    none. Two readers use it: :func:`mode_for` for a prefix with ``fold``
    (``connection.``), and ``semantic_model.connection_model_allowed``. So the
    two readers of ``connection_model_orgs`` agree. Fence:
    ``test_connection_profiler.py::test_the_two_readers_of_connection_model_orgs_agree``.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    listed = frozenset(p.strip().lower() for p in str(raw or "").split(",") if p.strip())
    return ALL_ORGS in listed or org in listed


@functools.lru_cache(maxsize=32)
def _parse_orgs(raw: str) -> frozenset[str]:
    """The organization ids in ``raw``. Empty means none, and ``*`` (as one
    of the entries) means every organization."""
    return frozenset(part.strip() for part in raw.split(",") if part.strip())


def mode_for(feature: str) -> str:
    """The mode of ``feature`` for THIS call.

    The configured mode, and then the organization list. The organization
    comes from ``current_tenant()``. A call with no tenant is ``off``, also
    with ``*``, because every email job binds a tenant and a call without one
    is not a mailbox job. A tenant not on the list is ``off``, unless the
    list holds ``*``.

    A ``my_day.`` feature reads ``my_day_decide_orgs`` instead, so My Day
    starts for one organization with no change to email's list (WS-58
    MD-6a-1, ``my_day_feed.md`` §10.9 item 5). A ``crm.`` feature reads
    ``crm_decide_orgs`` (WS-53 CRM-Q26, ``crm_platform.md`` §18.11.2). A
    ``projects.`` feature reads ``projects_decide_orgs`` (DEC-1). The table
    :data:`PREFIXES` holds the rule.
    """
    settings = get_settings()
    mode = _parse_modes(settings.decide_feature_modes or "").get(feature, "off")
    if mode == "off":
        return "off"
    org = current_tenant()
    if not org:
        return "off"
    prefix = prefix_of(feature)
    raw_orgs = getattr(
        settings, prefix.orgs_setting if prefix else "decide_feature_orgs", "")
    if prefix is not None and prefix.fold:
        # SEM-13b: the one rule that the other reader of the list uses.
        return mode if org_listed(raw_orgs or "", org) else "off"
    orgs = _parse_orgs(raw_orgs or "")
    if ALL_ORGS not in orgs and str(org) not in orgs:
        return "off"
    return mode


def configured_on() -> tuple[str, ...]:
    """The features that the box settings put in ``on``, in their order.

    The startup check reads it, so it needs no tenant (EM-T5b-2 item 9). A
    feature is ``on`` here when its mode is ``on`` and the organization list
    names at least one organization. An empty list allows no organization,
    so nothing runs ``on``, and the check stays quiet.
    """
    settings = get_settings()
    if not _parse_orgs(settings.decide_feature_orgs or ""):
        return ()
    modes = _parse_modes(settings.decide_feature_modes or "")
    return tuple(f for f in FEATURES if modes.get(f) == "on")


# ── The comparison ──────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Comparison:
    """The two answers of one shadow call, as the log line needs them.

    ``old`` and ``new`` are booleans or option keys, never tenant text.
    ``confidence`` is set for a choice and ``probability`` for a boolean.
    ``extra`` holds feature-specific flags of the OLD answer, such as the old
    ``confident``, and each logs as ``old_<key>``. ``fields`` holds more keys
    and numbers, such as a margin or ``p_r0``, and each logs as it is named.

    WS-58 MD-6a-1: a packed request gives one comparison for each item and
    feature. ``feature`` names the feature of this one, and logs as
    ``decide_feature``. ``item`` is a key of the item, such as a signal id,
    and logs as ``decide_item``. ``qid`` is the question id, and
    :func:`shadow` sets ``request_id`` from it. Each is None for email, and
    a None field changes no log line.
    """

    old: Any
    new: Any
    agree: bool
    options: int
    confidence: float | None = None
    probability: float | None = None
    extra: Mapping[str, Any] = field(default_factory=dict)
    fields: Mapping[str, Any] = field(default_factory=dict)
    feature: str | None = None
    item: str | None = None
    qid: str | None = None
    request_id: str | None = None


def compare_boolean(
    old_of: Callable[[Any], bool], *, qid: str, threshold: float = 0.5
) -> Callable[[Any, Any], Comparison]:
    """A comparison for one boolean question.

    ``new`` is True when the probability is at ``threshold`` or above.
    """

    def _compare(old_result: Any, decision: Any) -> Comparison:
        probability = float(decision[qid].probability)
        old = bool(old_of(old_result))
        new = probability >= threshold
        return Comparison(
            old=old, new=new, agree=old == new, options=2, probability=probability
        )

    return _compare


def compare_choice(
    old_key_of: Callable[[Any], str],
    *,
    qid: str,
    options: int,
    extra_of: Callable[[Any], Mapping[str, Any]] | None = None,
    keys: Collection[str] | None = None,
) -> Callable[[Any, Any], Comparison]:
    """A comparison for one choice question. Keys are compared as given.

    With ``keys``, an answer that is not one of our option keys logs as
    ``"unknown"``, so the log never carries a raw string from the vendor.
    The log also gets the margin of the top two probabilities (§6A.14
    "Question conventions").
    """

    def _compare(old_result: Any, decision: Any) -> Comparison:
        answer = decision[qid]
        old = old_key_of(old_result)
        new = answer.choice if keys is None or answer.choice in keys else "unknown"
        return Comparison(
            old=old,
            new=new,
            agree=old == new,
            options=options,
            confidence=answer.confidence,
            extra=dict(extra_of(old_result)) if extra_of else {},
            fields={"margin": top_margin(answer.probabilities)},
        )

    return _compare


def score_level(answer: Any, levels: Sequence[str]) -> str | None:
    """The level key of a score answer, or None when it is not one of ours.

    The Console's ``level`` wins when it is one of ``levels``. A ``level``
    that is not one of ours is no answer. With no ``level``, the 0-based
    position ``score`` picks the level, rounded half up. A position outside
    the scale is no answer.
    """
    level = getattr(answer, "level", None)
    if isinstance(level, str):
        return level if level in levels else None
    score = getattr(answer, "score", None)
    if isinstance(score, str):
        return score if score in levels else None
    if isinstance(score, bool) or not isinstance(score, int | float):
        return None
    if not math.isfinite(score):
        return None
    position = math.floor(score + 0.5)
    return levels[position] if 0 <= position < len(levels) else None


def compare_score(
    old_level_of: Callable[[Any], str],
    *,
    qid: str,
    levels: Sequence[str],
) -> Callable[[Any, Any], Comparison]:
    """A comparison for one score question (WS-58 MD-6a-1, §10.6 item 2).

    ``old_level_of`` gives the old-path level key. An answer that is not one
    of ``levels`` logs as ``"unknown"`` (:func:`score_level`), so the log
    never carries a raw string from the vendor.
    """
    keys = tuple(levels)

    def _compare(old_result: Any, decision: Any) -> Comparison:
        answer = decision[qid]
        old = old_level_of(old_result)
        new = score_level(answer, keys) or "unknown"
        return Comparison(
            old=old,
            new=new,
            agree=old == new,
            options=len(keys),
            confidence=getattr(answer, "confidence", None),
            fields={"margin": top_margin(getattr(answer, "probabilities", {}) or {})},
        )

    return _compare


# ── The helper ──────────────────────────────────────────────────────────────

#: One request: the state and its questions.
Request = tuple[Any, Mapping[str, Any]]

#: What a site hands over: one request, a list of requests, or None to skip.
Build = Callable[[], "Request | list[Request] | None"]


def chunk_requests(
    state: Any, questions: Mapping[str, Any], size: int = QUESTION_LIMIT,
) -> list[Request]:
    """One state and many questions, as requests of at most ``size`` (16).

    DEC-1. A ``build`` returns this list. :func:`ask` and :func:`shadow` run
    the requests at the same time inside one bound, and merge the answers by
    question id, in the order of ``questions``. EACH request holds the full
    ``state``. So 40 questions give 3 requests: 16, 16 and 8. A call with no
    question gives an empty list, which :func:`ask` reads as ``no_question``.
    """
    from acb_llm import split_questions

    return [(state, part) for part in split_questions(dict(questions), size)]


@dataclass(frozen=True)
class _Asked:
    """The merged answer of all the requests of one call."""

    decision: Any
    request_ids: tuple[str | None, ...]
    latency_ms: int
    questions: int
    requests: int
    #: Each question id, and the request id of the request that asked it.
    request_of: Mapping[str, str | None] = field(default_factory=dict)


def _requests_of(built: Any) -> list[Request]:
    """The requests a ``build`` returned. A tuple is one request, a list is
    many, and a request with no questions is dropped."""
    if built is None:
        return []
    many = built if isinstance(built, list) else [built]
    return [(state, questions) for state, questions in many if questions]


#: The reason of the last call in this task that got no decision, or None.
#: WS-53 CRM-Q26: the note-label step reads it after :func:`ask` returns
#: None, to tell a failure of its own batch from an outage. It changes no
#: answer and no log line, so every other caller is as before.
_LAST_NO_ANSWER: ContextVar[str | None] = ContextVar("decide_last_no_answer", default=None)


def last_no_answer() -> str | None:
    """Why the last :func:`ask` of this task got no decision, or None after
    a decision. A reason code only, never tenant text."""
    return _LAST_NO_ANSWER.get()


def _no_answer(
    ids: Mapping[str, Any], *, on: bool, shadow_event: str, reason: str,
    level: str = "info", **extra: Any,
) -> None:
    """Log why a call got no decision. Keys and words only, no tenant text.

    In ``shadow`` the old answer acts, so each cause keeps its EM-T5 line
    (``decide.fallback``, ``decide.shadow_failed``). In ``on`` the email
    stays undecided (D-EM-8), and every cause logs ``decide.unavailable``
    with its reason (§10.4.8 EM-T5b-2 item 5).
    """
    _LAST_NO_ANSWER.set(reason)
    if on:
        _log.warning("decide.unavailable", **ids, decide_reason=reason, **extra)
    elif shadow_event == "decide.fallback":
        getattr(_log, level)(shadow_event, **ids, decide_reason=reason, **extra)
    else:
        getattr(_log, level)(shadow_event, **ids, error_type=reason, **extra)


async def _ask_all(
    feature: str,
    ids: Mapping[str, Any],
    requests: list[Request],
    attribution: Mapping[str, Any],
    *,
    on: bool = False,
    bound_s: float | None = None,
) -> _Asked | None:
    """All the ``decide`` requests of one call, at the same time, inside one
    bound. Returns the merged answers, or None.

    Never raises. One failed request means no decision, because a partial
    set of answers is not a decision about the email (§10.4.8 item 7). Each
    failure logs its own line. ``on`` selects the bound
    (:data:`ON_BOUND_S`, else :data:`SHADOW_BOUND_S`) and the log lines.

    WS-17 EM-T4b (items 16 and 19): the call holds ONE permit of the email
    cap for all of its requests, and the daily budget counts each request.
    In ``on`` the wait for the permit counts inside the bound. In
    ``shadow`` the call takes a permit only when one is free, or it logs
    ``decide.shadow_skipped`` with ``reason=cap`` and asks nothing. A spent
    budget in ``enforce`` asks nothing and gives the reason ``budget``.
    A request that gets no answer counts nothing (review round 1, finding
    B). The gather returns each failure and never raises, so this function
    settles the charge itself after the slot. Outside the automation scope
    none of this binds.
    """
    # The package attributes, as `acb_skills/decide_tools.py` reads them, so
    # one monkeypatch of `acb_llm.decide` reaches every caller.
    from acb_llm import DecideRequestInvalid, DecideUnavailable, Decision
    from acb_llm import decide as facade
    from email_ingestion.llm_cap import LLMBudgetExhausted, NoFreeSlot, llm_slot

    async def _send() -> tuple[Any, list[Any]]:
        # The slot wraps the leaf `decide` awaits only (EM-T4b item 17). This
        # gather is the ONE call that is not a leaf and that the AST fence
        # lets into a slot (`test_email_llm_cap.py`, GATHER_EXCEPTION).
        async with llm_slot(requests=len(requests), wait=on, settle=False) as charge:
            results = await asyncio.gather(
                *(facade(state, questions, **attribution) for state, questions in requests),
                return_exceptions=True,
            )
        return charge, results

    started = time.monotonic()
    try:
        charge, results = await asyncio.wait_for(
            _send(), timeout=(bound_s if on and bound_s else ON_BOUND_S) if on else SHADOW_BOUND_S,
        )
    except NoFreeSlot:
        # Shadow only: the cap is full, so the shadow asks nothing (item 16).
        _log.info("decide.shadow_skipped", **ids, reason="cap")
        return None
    except LLMBudgetExhausted:
        # `enforce`, past the limit: no Router call (item 12, F1).
        _no_answer(ids, on=on, shadow_event="decide.fallback", reason="budget")
        return None
    except TimeoutError:
        _no_answer(ids, on=on, shadow_event="decide.fallback", reason="timeout")
        return None
    except Exception as exc:  # a broken facade never stops triage
        _no_answer(ids, on=on, shadow_event="decide.shadow_failed",
                   reason=type(exc).__name__, level="warning")
        return None

    failures = [r for r in results if isinstance(r, BaseException)]
    # EM-T4b review round 1, finding B: a request that got no answer gives its
    # count back, and the 50% and 100% lines log for the rest. Never raises.
    await charge.settle(failed=len(failures))
    if failures:
        invalid = next((e for e in failures if isinstance(e, DecideRequestInvalid)), None)
        unavailable = next((e for e in failures if isinstance(e, DecideUnavailable)), None)
        if invalid is not None:
            # A caller bug. Loud, and it never stops triage (item 8).
            _log.error(
                "decide.request_invalid" if on else "decide.shadow_invalid",
                **ids,
                decide_reason=invalid.reason,
                decide_status=invalid.status,
            )
            if on:
                _no_answer(ids, on=True, shadow_event="", reason="request_invalid")
        elif unavailable is not None:
            _no_answer(ids, on=on, shadow_event="decide.fallback",
                       reason=unavailable.reason)
            starts = (_MY_DAY_COOLDOWN_STATUSES if feature.startswith(_402_ONLY_PREFIXES)
                      else _COOLDOWN_STATUSES)
            if getattr(unavailable, "status", None) in starts:
                _start_cooldown(ids, unavailable.status, feature)
        else:
            # The type name only. A message can quote the request.
            _no_answer(ids, on=on, shadow_event="decide.shadow_failed",
                       reason=type(failures[0]).__name__, level="warning")
        return None

    try:
        answers: dict[str, Any] = {}
        for decision in results:
            answers.update(decision.answers)
        request_ids = tuple(getattr(d, "request_id", None) for d in results)
        merged = Decision(answers=MappingProxyType(answers), request_id=request_ids[0])
        request_of = {
            qid: rid
            for (_state, questions), rid in zip(requests, request_ids, strict=True)
            for qid in questions
        }
    except Exception as exc:  # a reply that is not a Decision never stops triage
        _no_answer(ids, on=on, shadow_event="decide.shadow_failed",
                   reason=type(exc).__name__, level="warning")
        return None
    return _Asked(
        decision=merged,
        request_ids=request_ids,
        latency_ms=_ms(started),
        questions=sum(len(q) for _, q in requests),
        requests=len(requests),
        request_of=MappingProxyType(request_of),
    )


@dataclass(frozen=True)
class Rider:
    """The questions of a second feature on the request of :func:`ask` (WN-5).

    - ``feature``: the feature of the rider. In ``off`` it never rides.
    - ``size``: how many questions it adds.
    - ``questions``: builds them. It runs only when a request has room for
      them, so the caller knows from it that the question is asked. An empty
      answer means that the rider does not ride.
    - ``read``: reads its own answers, keeps the result for its caller, and
      returns the log fields (keys and numbers only).
    """

    feature: str
    size: int
    questions: Callable[[], Mapping[str, Any]]
    read: Callable[[Any], Mapping[str, Any]]


def rider_kw(rider: Rider | None) -> dict[str, Any]:
    """The keyword of a rider for the next step, or ``{}``. With no rider each
    call keeps its old arguments."""
    return {} if rider is None else {"rider": rider}


def _with_rider(
    requests: list[Request], rider: Rider | None, ids: Mapping[str, Any],
) -> list[Request] | None:
    """``requests`` with the questions of ``rider`` on the first one that has
    room under :data:`QUESTION_LIMIT`, or None when it does not ride. The given
    requests stay as they are."""
    if rider is None or mode_for(rider.feature) == "off":
        return None
    at = next((i for i, (_state, questions) in enumerate(requests)
               if len(questions) + rider.size <= QUESTION_LIMIT), None)
    if at is None:
        return None
    try:
        extra = rider.questions()
    except Exception as exc:  # a bad rider never stops the host
        _log.warning("decide.rider_failed", **ids, rider=rider.feature,
                     error_type=type(exc).__name__)
        return None
    if not extra:
        return None
    state, questions = requests[at]
    return [*requests[:at], (state, {**questions, **extra}), *requests[at + 1:]]


def _rider_may_be_the_cause() -> bool:
    """Whether the last failure can come from the questions of a rider. The
    Console and the facade both refuse a whole answer for one missing or bad
    part. A timeout, a spent budget, a cool-down, a 402, a 403 and a disabled
    switch say nothing about the questions, so they get no second request."""
    reason = last_no_answer() or ""
    return reason in ("request_invalid", "HTTP 502") or reason.startswith("unreadable")


def _read_rider(rider: Rider, asked: _Asked, ids: Mapping[str, Any]) -> None:
    """Read the answers of ``rider`` in its own try. A bad value gives no
    result, and the host answer stands."""
    try:
        fields = dict(rider.read(asked.decision))
        line = {**fields, **ids, "rider": rider.feature,
                "request_ids": list(asked.request_ids)}
    except Exception as exc:
        _log.warning("decide.rider_failed", **ids, rider=rider.feature,
                     error_type=type(exc).__name__)
        return
    _log.info("decide.rider_decided", **line)


def _ms(started: float) -> int:
    return int((time.monotonic() - started) * 1000)


def _named_by_feature[F: Callable[..., Awaitable[Any]]](fn: F) -> F:
    """Name each model call of ``fn`` by its feature (AI-call attribution).

    :func:`ask` and :func:`shadow` take the feature first, as
    ``email.rule_match``. Inside, the run context names the agent so, and
    both the ``decide`` request and the old LLM call report it. The agent
    before the call comes back after it. A chat agent such as
    ``email-assistant`` keeps its own name (``acb_common.automation_agent_scope``).
    Spec: ``customer_console.md`` §4.3a.
    """

    @functools.wraps(fn)
    async def _wrapped(feature: str, *args: Any, **kwargs: Any) -> Any:
        with automation_agent_scope(feature):
            return await fn(feature, *args, **kwargs)

    return _wrapped  # type: ignore[return-value]


def _log_ids(
    feature: str,
    account_id: str | None,
    message_id: str | None,
    ids: Mapping[str, Any] | None,
) -> dict[str, Any]:
    """The ids of each log line of one call. Keys and numbers only.

    With no ``ids``, the email shape, exactly as before: the feature, the
    account id and the message id. With ``ids`` (WS-58 MD-6a-1), the feature
    and the caller's own map. An email keyword that is set joins it. No
    entry of ``ids`` can rename the feature.
    """
    if ids is None:
        return {
            "decide_feature": feature,
            "account_id": account_id,
            "message_id": str(message_id) if message_id is not None else None,
        }
    out: dict[str, Any] = {"decide_feature": feature}
    if account_id is not None:
        out["account_id"] = account_id
    if message_id is not None:
        out["message_id"] = str(message_id)
    out.update((k, v) for k, v in ids.items() if k != "decide_feature")
    return out


def _attribution(module_slug: str | None) -> dict[str, Any]:
    """The run context's attribution, with ``module_slug`` as the app when the
    caller names one. With None it is the bare ``run_attribution()`` of
    before, so a test that replaces it with a function of no argument still
    works."""
    from acb_llm.routed import run_attribution

    if module_slug:
        return dict(run_attribution(module_slug=module_slug))
    return run_attribution()


@_named_by_feature
async def ask[R](
    feature: str,
    *,
    account_id: str | None = None,
    message_id: str | None = None,
    build: Build,
    read: Callable[[Any], tuple[R, Mapping[str, Any]]],
    member: str | None = None,
    ids: Mapping[str, Any] | None = None,
    module_slug: str | None = None,
    bound_s: float | None = None,
    rider: Rider | None = None,
) -> R | None:
    """In ``on``: ask ``decide``, and return what ``read`` makes of the answer.

    EM-T5b-2 (§10.4.8). No LLM call is made here, and none is made when this
    returns None (D-EM-8): the caller leaves the email undecided.

    DEC-1: ``ask`` reads :func:`mode_for` itself. An ``off`` feature returns
    None at once, with no call (:func:`last_no_answer` gives ``mode_off``), so
    the caller's fallback serves. ``shadow`` and ``on`` both ask. A caller that
    runs a shadow beside an old path (:func:`shadow`) does not use ``ask``.
    The callers still check :func:`mode_for` first, to skip the work of a
    question. That check is now a saving and no longer the only guard.

    - ``build``: the request or requests, as for :func:`shadow`.
    - ``read``: turns the merged ``Decision`` into ``(result, log_fields)``.
      The fields are keys and numbers only. A ``read`` that raises means no
      decision.
    - ``member``: the mailbox owner, read from ``email_accounts.user_id`` by
      the account id the server holds. It is a stored fact, so it goes as a
      proven member (H-73, as ``scheduler_hooks.as_mailbox_owner`` binds it).
      A deployment Router key refuses a call that names no member. None keeps
      the member of the run context.
    - ``ids`` (WS-58 MD-6a-1): the log ids of a caller that is not a mailbox,
      keys and numbers only. ``account_id`` and ``message_id`` stay the email
      keywords (:func:`_log_ids`).
    - ``module_slug`` (WS-58 MD-6a-1): the app that the call bills, such as
      ``my_day``. None takes the app of the feature prefix (:func:`module_of`,
      DEC-1: ``projects.align`` bills ``projects``). An email feature keeps
      the run context's app, and then ``email``.
    - ``bound_s`` (DEC-2b): a bound for THIS call, in seconds, in place of
      :data:`ON_BOUND_S`. None keeps :data:`ON_BOUND_S`. A step that sits in
      front of a bounded old call uses it, so the two waits stay short.
    - ``rider`` (WN-5): the questions of a second feature (:class:`Rider`). They
      go on one of these requests and add none. When the call with them gets a
      refused request, an unreadable answer or an HTTP 502, it runs one more
      time without them. Without a rider this function is as before.

    Returns None with no Router call while the organization is in the
    cool-down of the feature's area (:data:`REFUSAL_COOLDOWN_S` after a
    refused verdict: 402 or 403 for email, 402 only for My Day, CRM and
    Projects).
    Returns None on every failure: a timeout past :data:`ON_BOUND_S`,
    ``DecideUnavailable``, ``DecideRequestInvalid``, a reply that is not a
    ``Decision``, or a ``read`` that cannot read it. Each logs
    ``decide.unavailable`` with its reason. A success logs
    ``decide.decided``. Never raises.
    """
    ids = _log_ids(feature, account_id, message_id, ids)
    _LAST_NO_ANSWER.set(None)
    if mode_for(feature) == "off":
        # DEC-1: an `off` feature makes no call, builds no question and logs
        # nothing. The caller's fallback serves. `shadow` and `on` go on.
        _LAST_NO_ANSWER.set("mode_off")
        return None
    if _cooling(current_tenant(), feature):
        # A 402 or 403 came back within REFUSAL_COOLDOWN_S. No Router call.
        _no_answer(ids, on=True, shadow_event="", reason="cooldown")
        return None
    try:
        requests = _requests_of(build())
    except Exception as exc:  # a bad question is no decision, never a crash
        _no_answer(ids, on=True, shadow_event="",
                   reason=f"build_failed:{type(exc).__name__}")
        return None
    if not requests:
        _no_answer(ids, on=True, shadow_event="", reason="no_question")
        return None

    attribution = dict(_attribution(module_of(feature, module_slug)))
    if member and "@" in member:
        attribution["member"] = member
        attribution["member_proven"] = True
    attribution["module_slug"] = attribution.get("module_slug") or "email"

    async def _attempt(sent: list[Request]) -> tuple[_Asked, R, Mapping[str, Any]] | None:
        asked = await _ask_all(feature, ids, sent, attribution, on=True, bound_s=bound_s)
        if asked is None:
            return None
        try:
            result, fields = read(asked.decision)
            return asked, result, fields
        except Exception as exc:  # an answer we cannot read is no decision
            _no_answer(ids, on=True, shadow_event="",
                       reason=f"unreadable:{type(exc).__name__}")
            return None

    ridden = _with_rider(requests, rider, ids)
    got = await _attempt(requests if ridden is None else ridden)
    if got is None and ridden is not None and _rider_may_be_the_cause():
        # One more request, and only here: the triage must not pay for a rider.
        _log.warning("decide.rider_dropped", **ids, rider=rider.feature,
                     decide_reason=last_no_answer())
        _LAST_NO_ANSWER.set(None)
        ridden = None
        got = await _attempt(requests)
    if got is None:
        return None
    asked, result, fields = got
    record: dict[str, Any] = dict(fields)
    record.update(
        ids,
        latency_ms=asked.latency_ms,
        request_id=asked.request_ids[0],
        request_ids=list(asked.request_ids),
        questions=asked.questions,
        requests=asked.requests,
    )
    _log.info("decide.decided", **record)
    if ridden is not None:
        _read_rider(rider, asked, ids)
    return result


#: What :func:`shadow` hands to ``record``: the comparisons of one call.
Record = Callable[[list[Comparison]], Awaitable[Any]]


@_named_by_feature
async def shadow[T](
    feature: str,
    old: Callable[[], Awaitable[T]],
    *,
    account_id: str | None = None,
    build: Build,
    compare: Callable[[T, Any], Comparison | list[Comparison]],
    message_id: str | None = None,
    ids: Mapping[str, Any] | None = None,
    module_slug: str | None = None,
    features: Collection[str] | None = None,
    record: Record | None = None,
    detach: bool = False,
) -> T:
    """Run the old call, and in ``shadow`` mode ask ``decide`` beside it.

    ALWAYS returns the old call's result, and re-raises its exception.

    - ``old``: a no-argument function that makes the old LLM call.
    - ``build``: returns one ``(state, questions)`` request, a LIST of them,
      or None to skip ``decide`` for this call. It runs only in ``shadow``
      mode. A list runs at the same time, inside the one bound.
    - ``compare``: turns the old result and the merged ``Decision`` into a
      :class:`Comparison` for the log line, or a list of them, one for each
      item and feature of a packed request. Each logs its own line.
    - ``message_id``: the email this call is about. Each log line holds it,
      so a reader can find the email without its text.

    WS-58 MD-6a-1 (``my_day_feed.md`` §10.6 item 2, §10.9 item 4):

    - ``ids``, ``module_slug``: as for :func:`ask`.
    - ``features``: the features of a packed request. The call asks when ONE
      of them is in ``shadow``, and the builder adds only the questions of
      such a feature. Without it, ``feature`` alone decides, as before.
    - ``record``: an async callable that gets the comparisons, after the
      log lines. A failed ``record`` logs ``decide.shadow_record_failed``
      and never reaches the caller.
    - While the organization is in its cool-down, the call asks nothing and
      logs ``decide.shadow_skipped`` with ``reason=cooldown``, as :func:`ask`
      refuses. Before MD-6a-1 a shadow went on calling after a 402.
    """
    if features is None:
        active = mode_for(feature) == "shadow"
    else:
        active = any(mode_for(f) == "shadow" for f in features)
    if not active:
        return await old()

    ids = _log_ids(feature, account_id, message_id, ids)
    if _cooling(current_tenant(), feature):
        # A 402 or 403 came back within REFUSAL_COOLDOWN_S. No Router call.
        _log.info("decide.shadow_skipped", **ids, reason="cooldown")
        return await old()
    try:
        requests = _requests_of(build())
    except Exception as exc:  # a bad question never stops triage
        _log.warning("decide.shadow_failed", **ids, error_type=type(exc).__name__)
        requests = []
    if not requests:
        _log.info("decide.shadow_skipped", **ids)
        return await old()

    task = asyncio.create_task(
        _ask_all(feature, ids, requests, _attribution(module_of(feature, module_slug)))
    )
    try:
        result = await old()
    except BaseException:
        task.cancel()
        raise
    if detach:
        # The member's answer leaves now. The shadow ends in the background,
        # still bounded by SHADOW_BOUND_S, and logs when it ends. A strong
        # reference keeps the task from collection.
        bg = asyncio.create_task(
            _finish_shadow(task, ids, result, compare, record))
        _BACKGROUND.add(bg)
        bg.add_done_callback(_BACKGROUND.discard)
        return result
    # The task is bounded by SHADOW_BOUND_S from its start, so this wait adds
    # at most that much to the old answer.
    await _finish_shadow(task, ids, result, compare, record)
    return result


#: Strong references to the detached shadow tasks (asyncio keeps weak ones).
_BACKGROUND: set[asyncio.Task] = set()


async def _finish_shadow(
    task: asyncio.Task, ids: Mapping[str, Any], result: Any,
    compare: Callable[[Any, Any], Comparison | list[Comparison]],
    record: Record | None,
) -> None:
    """Wait for the shadow request, log the comparison and record it."""
    asked = await task
    if asked is not None:
        made = _log_comparison(ids, result, asked, compare)
        if record is not None and made:
            try:
                await record(made)
            except Exception as exc:  # a lost row never breaks the old path
                _log.warning("decide.shadow_record_failed", **ids,
                             error_type=type(exc).__name__)


def _log_comparison(
    ids: Mapping[str, Any],
    result: Any,
    asked: _Asked,
    compare: Callable[[Any, Any], Comparison | list[Comparison]],
) -> list[Comparison]:
    """Log one ``decide.shadow`` line for each comparison, and return them.

    A comparison with a ``qid`` gets the request id of the request that
    asked it. A comparison with no ``feature``, ``item`` or ``qid`` (each
    email site) logs exactly the line of before.
    """
    try:
        made = compare(result, asked.decision)
    except Exception as exc:  # the log line must never break triage
        _log.warning("decide.shadow_failed", **ids, error_type=type(exc).__name__)
        return []
    out: list[Comparison] = []
    for cmp in made if isinstance(made, list) else [made]:
        if cmp.qid is not None and cmp.request_id is None:
            cmp = replace(cmp, request_id=asked.request_of.get(cmp.qid))
        line: dict[str, Any] = {f"old_{k}": v for k, v in cmp.extra.items()}
        line.update(cmp.fields)
        # The fixed keys win over a feature's own, so no feature can rename them.
        line.update(
            ids,
            old=cmp.old,
            new=cmp.new,
            agree=cmp.agree,
            confidence=cmp.confidence,
            probability=cmp.probability,
            latency_ms=asked.latency_ms,
            options=cmp.options,
            request_id=(cmp.request_id if cmp.request_id is not None
                        else asked.request_ids[0]),
            request_ids=list(asked.request_ids),
            questions=asked.questions,
            requests=asked.requests,
        )
        if cmp.feature is not None:
            line["decide_feature"] = cmp.feature
        if cmp.item is not None:
            line["decide_item"] = cmp.item
        _log.info("decide.shadow", **line)
        out.append(cmp)
    return out
