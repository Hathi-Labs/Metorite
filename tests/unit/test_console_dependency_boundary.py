"""CP-2b — the tenant deployable must not depend on the Customer Console.

Spec: ``project-docs/specs/customer_console.md`` §6(d), §6(e), §6(j) · clauses
6, 11 and 12's structural halves.

⚠️ **These fences take NO database, deliberately.** Folded into
``tests/unit/test_deployment_resolve_cache.py`` they would skip whenever
``TENANT_LADDER_DATABASE_URL`` is unset — which is precisely the disarmed-gate
failure (CP-3) the whole of §6(i) exists to prevent. A structural fence that
skips is a fence that was never there.

## Why a fence at all, when the import would obviously fail at runtime

**It would not fail.** ``pyproject.toml`` installs ``customer-console`` into the
**root** workspace venv on purpose — *"the root test suite imports
`customer_console`, so it must be installed into the shared venv by `uv sync` or
CI fails with ModuleNotFoundError"*. So::

    from customer_console.lifecycle import capabilities_of   # inside acb_auth

is **green in pytest and broken in the deployable**: the gateway image installs
the gateway's own dependency closure, which does not contain it. That is the
single most likely way CP-2b gets built wrong, and it is invisible to every
test that does not look at the packaging.

The two halves are not redundant. The manifest read (1) catches somebody
*declaring* the dependency; the source scan (2) catches an import the root venv
already satisfies, which no manifest and no runtime assertion sees until a
container is built. **(2) is the load-bearing half.**

Both are **ratchets** in the established style of ``test_db_engine_seam.py``:
they pass on day one, which is the point and is not evidence they work. Each
was shown red first by adding the offending requirement / the offending import,
watching exactly it fail, and taking it back out.
"""

from __future__ import annotations

import ast
import tomllib
from functools import cache
from pathlib import Path

from tests.unit._word_check import may_hold

_REPO = Path(__file__).resolve().parents[2]

#: The distribution name a tenant-side manifest must never require, and the
#: import name a tenant-side module must never import. Two spellings of one
#: package (hatch normalises ``customer-console`` → ``customer_console``), so
#: both are checked rather than one being assumed to imply the other.
_CONSOLE_DIST = "customer-console"
_CONSOLE_MODULE = "customer_console"

#: The manifests that describe what ships INSIDE the tenant deployable.
#:
#: The gateway's own manifest is the container's closure; ``acb_auth``'s is the
#: seam CP-2b's client lives in, and a dependency added there reaches every
#: service that depends on ``acb_auth`` — which is all of them.
_TENANT_MANIFESTS: tuple[str, ...] = (
    "apps/services/gateway/pyproject.toml",
    "packages/acb_auth/pyproject.toml",
)

#: The source trees that are compiled into the tenant deployable.
_TENANT_SOURCE_ROOTS: tuple[str, ...] = (
    "packages",
    "apps/services/gateway",
)


def _requirement_names(manifest: Path) -> set[str]:
    """Every requirement name in *manifest*, normalised, dependency groups too.

    Parsed as TOML rather than grepped: a requirement carrying a version
    specifier, an extra or an environment marker (``customer-console[foo]>=1;
    python_version >= '3.12'``) is the same dependency, and a substring match
    over the file would also read this test's own prose in a comment as a
    violation.
    """
    data = tomllib.loads(manifest.read_text(encoding="utf-8"))
    raw: list[str] = list(data.get("project", {}).get("dependencies", []) or [])
    for group in (data.get("dependency-groups", {}) or {}).values():
        raw.extend(g for g in group if isinstance(g, str))
    for extra in (
        data.get("project", {}).get("optional-dependencies", {}) or {}
    ).values():
        raw.extend(extra)

    names: set[str] = set()
    for spec in raw:
        # Strip marker, then extras, then any version specifier. PEP 508 names
        # are what remains up to the first non-name character.
        head = spec.split(";", 1)[0].strip()
        head = head.split("[", 1)[0]
        for stop in ("==", ">=", "<=", "~=", "!=", ">", "<", "@", " "):
            head = head.split(stop, 1)[0]
        if head:
            names.add(head.strip().lower().replace("_", "-"))
    return names


def _python_files() -> list[Path]:
    out: list[Path] = []
    for rel in _TENANT_SOURCE_ROOTS:
        root = _REPO / rel
        out.extend(
            p for p in root.rglob("*.py")
            if "__pycache__" not in p.parts and ".venv" not in p.parts
        )
    return out


@cache
def _tree(path: Path) -> ast.Module:
    # utf-8-sig: at least one module in the tree carries a BOM, and a leading
    # ﻿ is a syntax error to ast.parse.
    return ast.parse(path.read_text(encoding="utf-8-sig"), filename=str(path))


def _may_name(path: Path, word: str) -> bool:
    """False when *path* cannot hold *word*, so a scan need not parse it."""
    return may_hold(path.read_text(encoding="utf-8-sig"), (word,))


def _imported_roots(path: Path) -> set[str]:
    """Top-level module names this file IMPORTS.

    AST, never text: ``console_resolve.py``'s module docstring argues at length
    about why it must not import ``customer_console``, and a grep would read
    that argument as the violation it forbids.
    """
    roots: set[str] = set()
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.Import):
            for alias in node.names:
                roots.add(alias.name.split(".", 1)[0])
        # `from . import x` has module=None and level>0 — never absolute.
        elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            roots.add(node.module.split(".", 1)[0])
    return roots


# ── §6(d) fence 1 — the manifest half ────────────────────────────────────────

def test_the_gateway_does_not_depend_on_the_customer_console() -> None:
    """No tenant-side manifest may REQUIRE the Customer Console.

    The Console is a separate deployable on a separate plane
    (``saas_multitenancy.md`` §0.9.2) holding a cross-tenant database. A tenant
    box that shipped it would have the code that answers *"how many customers
    do we have and what do they owe us"* installed beside the code that serves
    one customer's mail.
    """
    offenders = []
    for rel in _TENANT_MANIFESTS:
        manifest = _REPO / rel
        assert manifest.exists(), f"{rel} moved — this fence is now vacuous"
        if _CONSOLE_DIST in _requirement_names(manifest):
            offenders.append(rel)

    assert offenders == [], (
        f"tenant-side manifest(s) requiring {_CONSOLE_DIST!r}: {offenders}\n\n"
        "The capability decision is made where the state machine is "
        "(customer_console.lifecycle.capabilities_of) and only its RESULT "
        "crosses the wire — customer_console.md §6(d). The deployment stores "
        "the three booleans; it must never import the module that computes "
        "them."
    )


# ── §6(d) fence 2 — the source half, and the load-bearing one ────────────────

def test_no_tenant_module_imports_customer_console() -> None:
    """No module under ``packages/`` or the gateway may import it.

    This is the half that catches the real failure: the root workspace venv
    installs ``customer-console`` so the root test suite can import it, so such
    an import is **green in pytest and broken in the container**. The manifest
    check above cannot see it, because nobody had to declare anything.
    """
    files = _python_files()
    assert len(files) > 100, (
        f"only {len(files)} tenant-side Python files found — the sweep's roots "
        "are wrong and every assertion below is vacuous"
    )
    offenders = sorted(
        str(p.relative_to(_REPO)).replace("\\", "/")
        for p in files
        if _may_name(p, _CONSOLE_MODULE) and _CONSOLE_MODULE in _imported_roots(p)
    )
    assert offenders == [], (
        f"tenant-side module(s) importing {_CONSOLE_MODULE!r}:\n  "
        + "\n  ".join(offenders)
        + "\n\nGreen here, ModuleNotFoundError in the gateway image: the root "
          "venv installs customer-console for the root test suite, the "
          "gateway's own closure does not. See customer_console.md §6(d)."
    )


# ── Clause 11 — one caller, and the seat cap depends on it staying one ───────

#: The resolve client, and the modules allowed to reach it.
#:
#: A second call site is not a style problem: ``console_resolve`` allocates a
#: SEAT (via ``resolve_for_signin``). The proposed default for CP-2b was to wire
#: it behind ``acb_auth.access.resolve_access``, which has six production callers
#: — one of them (``gateway/routes/rooms.py``) fanning it over every participant
#: of a room. That would have fired one Console request and one seat allocation
#: per participant per room load, which is exactly the farmable cap clause 11
#: exists to prevent.
#:
#: ⚠️ **FOUR importers as of WS-31 CP-2f (2026-08-24), and no more.**
#: ``routes/signup.py`` calls a DIFFERENT function on this module —
#: ``provision_org_on_console``, which mirrors a provision and allocates no seat
#: by itself — and is likewise a **session-email-only** route (the owner is the
#: authenticated session, never the body). ``routes/seats.py`` (WS-30 SC-2a)
#: calls ``assign_seat_on_console`` / ``release_seat_on_console`` — and, since
#: WS-31 CP-2h slice 1 (D-SEAT-4), ``seat_overview_on_console`` — which allocate
#: **no** seat via ``resolve_for_signin``: all three drive the Console's
#: admin-gated, capped ``seat_admin`` door (``POST /registry/seats{,/release,
#: /overview}``), and it is likewise a **session-email-only** route (the acting
#: admin is the authenticated session's ``actor_email``, never the body; the org
#: is derived Console-side). A third FUNCTION on an already-named file is not a
#: fifth importer — the fence counts call SITES, and the property it protects
#: (nothing here allocates a seat) holds for the read by construction: it writes
#: nothing at all. What stays forbidden is wiring ANY of these functions behind
#: ``resolve_access`` = farmable seat burn.
#:
#: ⚠️ **The FOURTH entry — ``routes/admin/members.py``, WS-31 CP-2f — and the
#: argument for it, because "a fourth is the drift" was this list's own rule.**
#: It calls ``invite_member_on_console``, which writes an ``org_membership`` row
#: at ``status='invited'`` and **allocates no seat**: it never touches
#: ``resolve_for_signin``, and the Core-seat burn stays exactly where D19.3 put
#: it, at first resolve. The route is **session-email-only** on both subjects —
#: the acting admin is ``require_admin_user``'s authenticated identity and the
#: org is derived Console-side from placement ∩ membership — and it is already
#: gated on ``admin:members:invite``, so it is not reachable by fan-out. The
#: alternative was worse in the direction this fence exists to protect: without
#: it, an invited colleague has NO Console membership, so
#: ``deployment_visible_orgs`` returns nothing and their sign-in resolves
#: ``console-empty`` into the self-serve funnel that creates them an
#: organization of their own.
#:
#: A **FIFTH** importer is a new call site that no runtime assertion sees until a
#: customer's seat cap is exhausted. Widening this list again needs the same
#: thing this entry got: the argument, written down, next to the name.
#:
#: ⚠️ **The FIFTH entry — ``routes/v1_compat.py``, WS-31 CP-11 slice 3 — and the
#: argument for it, because the paragraph above is this list's own rule.**
#: It calls ``chat_completion_on_console`` and **allocates no seat**. It touches
#: neither ``resolve_for_signin`` nor any registry write: it spends AI CREDITS,
#: which is a different resource with a different door and a different table —
#: a ``cc_live_`` organization key against ``POST /v1/chat/completions``, not the
#: ``cc_depl_`` deployment key every other entry here presents
#: (``customer_console.md`` §6B.2 tabulates the pair).
#:
#: ⚠️ **This entry is the ONE that is not session-email-only, and that is not a
#: loophole.** The other four carry a provider-verified session email because
#: they name a PERSON to the registry. This one names nobody: the organization
#: is a property of the credential (``KeyCaller``), and the route makes no tenant
#: claim from its body or its headers — the ``X-CC-*`` values it forwards are
#: attribution for a usage row, never identity, and the Console binds them to
#: fields it never authorises against. So R11 holds here by there being no claim
#: to make, which is the same way the CP-2h seat READ satisfies it.
#:
#: What stays forbidden is unchanged: wiring ANY of these functions behind
#: ``resolve_access`` is farmable seat burn.
_RESOLVE_CLIENT = "packages/acb_auth/acb_auth/console_resolve.py"
_THE_ONE_CALLER = "apps/services/gateway/gateway/routes/signin.py"
_THE_SIGNUP_CALLER = "apps/services/gateway/gateway/routes/signup.py"
_THE_SEAT_CALLER = "apps/services/gateway/gateway/routes/seats.py"
_THE_INVITE_CALLER = "apps/services/gateway/gateway/routes/admin/members.py"
_THE_ROUTER_CALLER = "apps/services/gateway/gateway/routes/v1_compat.py"
#: ⚠️ **The SIXTH entry — ``gateway/main.py``, 2026-09-15 — and the argument for
#: it, because the paragraph above is this list's own rule.**
#:
#: It imports exactly ONE name, ``start_console_bootstrap``, from the lifespan,
#: and that function allocates no seat and names no person. It starts the
#: inbound sweep that provisions the TENANT half of organizations the Customer
#: Console already placed on this box — the repair for operator-created
#: customers, who had a registry entry, a placement, seats and an owner on the
#: Console and no tenant organization at all, so their owner signed in and was
#: told *"No organization is linked to this email"*.
#:
#: **It is not a route**, which is what makes it different in kind from the five
#: above: no request reaches it, so there is no caller to farm anything with. It
#: reads the registry and writes only the tenant plane.
#:
#: ⚠️ The entry is NARROWED by
#: ``test_the_lifespan_importer_touches_only_the_bootstrap_seam`` below — this
#: list admits the file, and that test admits only the one name. Widening the
#: list without that pairing would let a future edit call
#: ``resolve_for_signin`` from startup, which is precisely the drift the list
#: exists to catch.
_THE_LIFESPAN_CALLER = "apps/services/gateway/gateway/main.py"
#: The SEVENTH caller, added 2026-09-23 for **H-171**, and it is the same KIND
#: as ``_THE_ROUTER_CALLER`` rather than a new kind.
#:
#: 🔴 **The product's own AI was never metered.** ``acb_llm`` held zero
#: references to the Console, so the apps runtime, the email automation, the
#: assistants and the agents spent our vendor account and billed nobody.
#: Routing them is what closes that, and routing means reaching the one Console
#: client this fence guards.
#:
#: ⚠️ **It calls the chat hop and no other door.** That is
#: ``chat_completion_on_console`` and, since task 3542, its streamed twin
#: ``stream_completion_on_console``, the same hop that ``v1_compat`` streams
#: through. It also reads ``router_is_wired`` and the two error classes of
#: the hop (``ConsoleRouterUnavailable``, ``ConsoleRouterVerdict``), and,
#: since task 5883, ``router_tier_windows_on_console``: a read of the window
#: of each tier, with no member and no bill. Neither
#: hop allocates a seat or names a person, which is the property this list's
#: own message already records for ``v1_compat``. ``resolve_for_signin``, the
#: seat allocator this fence exists for, is not reachable from it.
#:
#: Advisory (R7). No ``_ALLOWED_NAMES`` set pins the names that ``routed.py``
#: reads from ``console_resolve``, so no test fails when that list grows.
_THE_IN_PRODUCT_AI_CALLER = "packages/acb_llm/acb_llm/routed.py"
#: ⚠️ **The EIGHTH entry — ``acb_llm/decide.py``, WS-31 CP-13c, 2026-09-24 —
#: and the argument for it, because the paragraph above is this list's own
#: rule.**
#:
#: It calls ``decide_on_console`` and nothing else. That function allocates no
#: seat and names no person to the registry. It spends AI credits on the
#: ``decide`` door, the same resource and the same credential pick as the fifth
#: entry's chat hop. The ``X-CC-*`` values it forwards are attribution, and on
#: the deployment arm ``X-CC-Member`` selects the tenant, so the CALLER of the
#: facade must pass a server-derived member (R11). The facade takes no member
#: from a request itself.
#:
#: **Why the facade and not a gateway route.** ``acb_llm.decide`` is the ONE
#: tenant seam for typed decisions (§6A.14 CP-13c), and every app caller goes
#: through it. ``console_resolve`` is the ONE Console HTTP client, so a second
#: client in ``acb_llm`` would be the defect this module's header forbids.
#:
#: ⚠️ The entry is NARROWED by
#: ``test_the_decide_facade_touches_only_the_decide_client`` below, the same
#: pairing the lifespan entry has.
_THE_DECIDE_CALLER = "packages/acb_llm/acb_llm/decide.py"
#: The speech gate (task 6836, 2026-12-26). It asks one yes-or-no question,
#: ``ai_allowed_on_console``. That door allocates no seat, writes no row and
#: spends nothing. It exists so that a closed organization does not spend on a
#: direct speech call. ``test_the_speech_gate_touches_only_its_question`` narrows it.
_THE_SPEECH_GATE_CALLER = "packages/acb_stt/acb_stt/gate.py"
#: ⚠️ **The NINTH entry — the APPROVE door, 2026-09-24 — and the argument,
#: because this list's own rule is that a new entry states one.**
#:
#: It imports exactly ONE name, ``invite_member_on_console``, and it is the
#: SAME name and the same call the invite door at ``_THE_INVITE_CALLER``
#: already makes. Both are provisioning doors for the same act: a person
#: becomes a member of this organization.
#:
#: **It allocates NO seat.** ``invite_member_on_console`` writes an
#: ``org_membership`` row with ``status='invited'`` and makes the colleague
#: *seat-assignable*; the admin still assigns the seat by hand at the capped
#: ``seat_admin`` door. Nothing here reaches ``resolve_for_signin``, which is
#: the function this whole list exists to ration, and
#: ``test_only_the_signin_path_may_allocate_a_seat`` still refuses it by name.
#:
#: **Why it had to be added rather than avoided.** Until 2026-09-24 the two
#: provisioning doors disagreed: invite mirrored, approve did not. CP-2f's own
#: docstring says what that cost — the approved colleague was "invisible to
#: ``GET /me/members``, a 404 at the seat-assign door", and their first sign-in
#: "offered to create them an org OF THEIR OWN". An approval, correctly
#: performed, produced a person the owner could not give a seat to.
#:
#: 📌 It is a **session-email-only** route like the first four: the actor is
#: ``admin.email`` from the authenticated context (R11), and the member is a
#: row already in ``access_request``, never a caller-supplied body field.
_THE_APPROVE_CALLER = "apps/services/gateway/gateway/routes/admin/access_requests.py"
#: ⚠️ **The TENTH entry — the customer billing proxy, H-152, 2026-09-28 — and
#: the argument, because this list's own rule is that a new entry states one.**
#:
#: It reads the customer's own billing: the balance, the seat grid, the roster,
#: the price list and the spend. It calls ``billing_read_on_console`` and
#: **allocates no seat**. Every door it reaches is a READ, and none of them
#: touches ``resolve_for_signin``.
#:
#: **Why it had to be added.** The billing pages read the Console with
#: ``CUSTOMER_CONSOLE_ORG_KEY``, which names ONE tenant, so a shared box showed
#: one tenant's balance to all of them. The per-box deployment key lives in the
#: gateway alone (§6(f)), so the read has to travel through here, exactly as
#: the seat overview does.
#:
#: 📌 It is a **session-email-only** route like the seat proxy: the actor is
#: ``user.email`` from the authenticated context (R11), and no route in it reads
#: a body, a query parameter or a path segment. The entry is NARROWED by
#: ``test_the_billing_proxy_touches_only_the_billing_read_client`` below.
_THE_BILLING_CALLER = "apps/services/gateway/gateway/routes/billing.py"
#: ⚠️ **The ELEVENTH entry — the embed door, CP-EMB, 2026-10-17 — and the
#: argument, because this list's own rule is that a new entry states one.**
#:
#: ``gateway/kb_index/embed.py`` is the ONE function that makes a vector for
#: Knowledge and for CRM note search. It calls ``embeddings_on_console`` and
#: **allocates no seat**. The door it reaches serves vectors and nothing else,
#: and it never touches ``resolve_for_signin``.
#:
#: **Why it had to be added.** The gateway's own ``/v1/embeddings`` needs an
#: OpenAI key that production does not hold, so no vector was made
#: (``customer_console.md`` §6A.16). The Router door serves the vectors on the
#: account the Console holds.
#:
#: 📌 Like the in-product AI hop, it names the member from the RUN CONTEXT
#: (``acb_llm.routed.run_attribution``), never from a request body. The entry
#: is NARROWED by ``test_the_embed_door_touches_only_the_embed_client`` below.
_THE_EMBED_CALLER = "apps/services/gateway/gateway/kb_index/embed.py"
#: ⚠️ **The TWELFTH entry — the admin org rename, CP-8, 2026-10-27 — and the
#: argument, because this list's own rule is that a new entry states one.**
#:
#: ``PATCH /admin/organization`` renames the tenant plane and commits. A
#: post-commit mirror then calls ``rename_org_on_console``, so the Console's
#: ``organization.name`` follows. That door writes one name and **allocates no
#: seat**. It never touches ``resolve_for_signin``.
#:
#: **Why it had to be added.** The two planes each kept a name and nothing
#: connected them. A customer admin renamed their org in the app, and the
#: Operator Console still showed the old name (``customer_console.md`` CP-8
#: "Rename an organization").
#:
#: 📌 It is a **session-email-only** route like the member doors: the actor is
#: ``admin.email`` from the authenticated context (R11), and the Console derives
#: the org from placement and membership. The entry is NARROWED by
#: ``test_the_rename_mirror_touches_only_the_rename_client`` below.
_THE_RENAME_CALLER = "apps/services/gateway/gateway/routes/admin/organization.py"
#: ⚠️ **The THIRTEENTH entry — the chat's voice input, VOX-1, 2026-11-08 —
#: and the argument, because this list's own rule is that a new entry states
#: one.**
#:
#: ``POST /chat/transcribe`` sends one spoken clip to the Console's metered
#: transcribe door (``customer_console.md`` §6A.10a) and answers the text. It
#: calls ``transcribe_on_console`` and **allocates no seat**. The door serves
#: a transcript and nothing else, and it never touches ``resolve_for_signin``.
#:
#: **Why it had to be added.** The door had no tenant caller (§6A.10a clause
#: 7), and ``projects_ai_chat.md`` §31 VOX-1 is that caller. A direct litellm
#: call from the gateway would bill nothing (§31.3 item 5).
#:
#: 📌 It is a **session-email-only** route: the member is ``user.email`` from
#: the authenticated context (R11), and it is proven only by the run context
#: that the session bound. The entry is NARROWED by
#: ``test_the_voice_route_touches_only_the_transcribe_client`` below.
_THE_TRANSCRIBE_CALLER = "apps/services/gateway/gateway/routes/chat_transcribe.py"
#: ⚠️ **The FOURTEENTH entry — the headless turn's meter, AUTO-8b-2d,
#: 2026-11-13 — and the argument, because this list's own rule is that a new
#: entry states one.**
#:
#: ``gateway/jobs/headless_turn.py`` reads the credits of the run of each
#: round through ``run_spend_on_console`` (``proactive_agent.md`` §4.4). It
#: is a READ of one sum, it **allocates no seat**, and it never touches
#: ``resolve_for_signin``.
#:
#: **Why it had to be added.** The turn may make a model call only when a
#: reader of its cost exists. The per-run spend lives in the Console's
#: ``usage_event``, and ``console_resolve`` is the ONE Console client, so a
#: second client in the job would be the defect this list exists to stop.
#:
#: 📌 It is not a route, so no request reaches it. The member is the payer of
#: the goal, read from the goal row and bound VERIFIED by
#: ``job_member_scope``, never a payload value (R11). The entry is NARROWED
#: by ``test_the_headless_meter_touches_only_the_run_spend_client`` below.
_THE_RUN_SPEND_CALLER = "apps/services/gateway/gateway/jobs/headless_turn.py"
#: ⚠️ **The FIFTEENTH entry — the AI vendor alert, AO-2, 2026-11-18 — and the
#: argument.**
#:
#: ``gateway/provider_alerts.py`` reads one alert word per vendor through
#: ``provider_health_on_console`` (``customer_console.md`` §6A.17b). It is a
#: READ with an empty body, it **allocates no seat**, and it never touches
#: ``resolve_for_signin``.
#:
#: **Why it had to be added.** The Console judges each vendor, and the box
#: owns the members, the bell and the push. Every arrow runs from the box to
#: the Console, so the box asks, through the ONE Console client.
#:
#: 📌 It is not a route, so no request reaches it. The org comes from
#: ``PROVIDER_ALERT_ORGS`` and the job worker, never from a payload (R5). The
#: entry is NARROWED by ``test_the_vendor_alert_touches_only_its_read`` below.
_THE_PROVIDER_ALERT_CALLER = "apps/services/gateway/gateway/provider_alerts.py"
#: ⚠️ **The stop of the gateway (task 7069, 2026-12-29).** ``routes/drain.py`` says
#: once, before the stop signal, that this box stops, so an answer that the stop
#: cuts is free. The body is empty, the door writes nothing and it **allocates no
#: seat**. The internal token guards the route, and Caddy answers 404 in public.
#: NARROWED by ``test_the_stop_step_touches_only_its_notice`` below.
_THE_STOP_CALLER = "apps/services/gateway/gateway/routes/drain.py"
#: ⚠️ **The SIXTEENTH entry — the sandbox meter, SBX-7b, 2026-12-04 — and the
#: argument.**
#:
#: ``acb_skills/sandbox_meter.py`` admits and records each sandbox step at the
#: two SBX-7a doors (``agent_sandbox.md`` §12.9, ``customer_console.md``
#: §6A.17c). It **allocates no seat** and never touches ``resolve_for_signin``.
#: It presents its own ``sandbox_meter`` key, never the Router key.
#:
#: **Why it had to be added.** The spend gate is in the Console, and
#: ``console_resolve`` is the ONE Console client. A second client in the
#: meter would be the defect this list exists to stop.
#:
#: 📌 It is not a route. The member is the PROVEN member of the run binding,
#: and the org is compared by slug with the bound org (R5). The entry is
#: NARROWED by ``test_the_sandbox_meter_touches_only_its_doors`` below.
_THE_SANDBOX_METER_CALLER = "packages/acb_skills/acb_skills/sandbox_meter.py"
#: ⚠️ **The SEVENTEENTH entry — the usage report, ORG-USAGE-1, 2026-12-13 —
#: and the argument.**
#:
#: ``GET /admin/usage/members`` (``routes/admin/usage.py``,
#: ``launch_surface.md`` §12) reads the credits of each member for 7 India
#: days through ``billing_read_on_console("usage_members", window=…)``. The
#: member's own read, ``GET /auth/me/usage`` (ORG-USAGE-3a), reads only the
#: caller's credits for the same days through
#: ``billing_read_on_console("usage_activity", scope="self", window=…)``.
#: Each is a READ, **allocates no seat**, and never touches
#: ``resolve_for_signin``.
#:
#: **Why it had to be added.** The credits live in the Console's
#: ``usage_event``, and ``console_resolve`` is the ONE Console client. The
#: report joins them to the counts of the tenant plane in one answer, so the
#: admin route asks the Console itself, the way the billing proxy does.
#:
#: 📌 Both are **session-email-only** routes. The actor is ``admin.email`` or
#: ``user.email`` from the authenticated context (R11), and the Console
#: derives the org from placement and membership. The entry is NARROWED by
#: ``test_the_usage_report_touches_only_the_billing_read`` below.
_THE_USAGE_REPORT_CALLER = "apps/services/gateway/gateway/routes/admin/usage.py"
#: ⚠️ **The EIGHTEENTH entry — the voice notes of a WhatsApp group, TC-8b,
#: task 6464, 2026-12-22 — and the argument.**
#:
#: ``gateway/voice_words.py`` sends the audio of ONE voice note to the Console's
#: metered transcribe door (``team_chats.md`` §7.11). FILES-5b (task 6804) split
#: it out of ``routes/team_chats/voice.py``, and a note that a member sends to
#: Mira uses it too (``whatsapp_assistant_channel.md`` §20.3). It **allocates no
#: seat** and never touches ``resolve_for_signin``.
#:
#: **Why it had to be added.** The org pays for the call, and the Console is
#: the one meter. A direct call of a speech vendor would bill nothing.
#:
#: 📌 The member is the payer of the group, read from the import or the link
#: row (``team_channels/payer.py``), or the member of the link of the phone. It
#: never comes from the message (R11). The entry is NARROWED by
#: ``test_the_voice_notes_touch_only_the_transcribe_client``.
_THE_VOICE_NOTE_CALLER = "apps/services/gateway/gateway/voice_words.py"
#: ⚠️ **The NINETEENTH entry — the landing decision, SGN-1, task 6614,
#: 2026-12-23 — and the argument.**
#:
#: ``acb_auth/landing.py`` reaches ``resolve_for_signin``, so it CAN allocate a
#: seat. It is the same call site as ``routes/signin.py``: that route is its one
#: caller (``test_the_landing_has_one_caller``), at the completion of a sign-in.
#: It refuses an address with no proof before it asks, and it does not ask for a
#: paused or a removed person.
#:
#: **Why it had to be added.** The decision reads the person row first and asks
#: the Console second (``signin_and_joining.md`` §4.1). That order is a rule of
#: ``acb_auth``, and not of a route.
#:
#: 📌 The address is the authenticated context's (R11). The entry is NARROWED by
#: ``test_the_landing_touches_only_the_resolve``.
_THE_LANDING_CALLER = "packages/acb_auth/acb_auth/landing.py"
#: 🔴 **THE TWENTY-FIRST CALLER, NAMED DELIBERATELY — SGN-8 (task 6621),
#: 2026-12-27 — and the argument.**
#:
#: ``routes/operator.py`` makes the company of ONE Console org, when an operator
#: makes a customer (``signin_and_joining.md`` §4.6). It reads the roster of
#: this deployment and calls the create that the sweep runs. It allocates no
#: seat and resolves no sign-in.
#:
#: **Why it had to be added.** Before it, only the sweep made that company, and
#: the sweep is behind its own flag. An owner could then not get in (task 6592).
#:
#: 📌 The name and the owner come from the Console, never from the request. The
#: entry is NARROWED by ``test_the_operator_door_touches_only_the_placed_org``.
_THE_OPERATOR_DOOR_CALLER = "apps/services/gateway/gateway/routes/operator.py"
#: The join by a mail domain (SGN-4c, ``signin_and_joining.md`` §4.4), two files.
#:
#: ``acb_auth/domain_join.py`` calls the join door and allocates no seat. Its two
#: callers are the press on **Join** and the landing, which finishes a join that
#: the Console did not hear. Each one completes a proved sign-in, so nothing
#: farms it. ``routes/signin_join.py`` reads two refusal words and calls nothing.
#: ``test_the_join_touches_only_its_door`` narrows both.
_THE_JOIN_CALLER = "packages/acb_auth/acb_auth/domain_join.py"
_THE_JOIN_PRESS = "apps/services/gateway/gateway/routes/signin_join.py"

#: ⚠️ **The TWENTY-SECOND entry — the push of module use, USG-3, task 7036,
#: 2026-12-28 — and the argument.**
#:
#: ``gateway/usage_push.py`` sends the daily totals of each member, and the
#: forget of a purged one (``operator_usage_analytics.md`` §5.3). It **allocates
#: no seat** and never touches ``resolve_for_signin``.
#:
#: **Why it had to be added.** The totals live on the box, and our staff read
#: them on the Console. Every arrow runs from the box to the Console, through the
#: ONE Console client.
#:
#: 📌 It is not a route. The org is the one that the job worker binds, and the
#: slug comes from the tenant row and the server map (R5). The entry is NARROWED
#: by ``test_the_usage_push_touches_only_its_doors``.
_THE_USAGE_PUSH_CALLER = "apps/services/gateway/gateway/usage_push.py"
_ALLOWED_CALLERS = (
    _THE_JOIN_CALLER,
    _THE_JOIN_PRESS,
    _THE_IN_PRODUCT_AI_CALLER,
    _THE_ONE_CALLER,
    _THE_SIGNUP_CALLER,
    _THE_SEAT_CALLER,
    _THE_INVITE_CALLER,
    _THE_ROUTER_CALLER,
    _THE_LIFESPAN_CALLER,
    _THE_DECIDE_CALLER,
    _THE_APPROVE_CALLER,
    _THE_BILLING_CALLER,
    _THE_EMBED_CALLER,
    _THE_RENAME_CALLER,
    _THE_TRANSCRIBE_CALLER,
    _THE_RUN_SPEND_CALLER,
    _THE_PROVIDER_ALERT_CALLER,
    _THE_STOP_CALLER,
    _THE_SANDBOX_METER_CALLER,
    _THE_USAGE_REPORT_CALLER,
    _THE_VOICE_NOTE_CALLER,
    _THE_SPEECH_GATE_CALLER,
    _THE_LANDING_CALLER,
    _THE_OPERATOR_DOOR_CALLER,
    _THE_USAGE_PUSH_CALLER,
)

#: The ONLY names ``usage_push.py`` may read from ``console_resolve``: its two
#: doors and their outage type (USG-3).
_USAGE_PUSH_ALLOWED_NAMES = frozenset({
    "push_usage_days_on_console", "forget_usage_on_console", "ConsoleUsageNoAnswer",
    "ConsoleUsageRefused", "ConsoleUsageUnavailable",
})

#: The ONLY names ``jobs/headless_turn.py`` may read from ``console_resolve``:
#: the run spend client and its outage type (AUTO-8b-2d).
_RUN_SPEND_ALLOWED_NAMES = frozenset({"run_spend_on_console", "ConsoleBillingUnavailable"})

#: The ONLY names ``provider_alerts.py`` may read from ``console_resolve``: the
#: vendor alert read and its outage type (AO-2).
_PROVIDER_ALERT_ALLOWED_NAMES = frozenset(
    {"provider_health_on_console", "ConsoleProviderHealthUnavailable"}
)

#: The ONLY names ``acb_skills/sandbox_meter.py`` may read from
#: ``console_resolve``: the two sandbox doors, the wiring question of the
#: sandbox key and their outage type (SBX-7b).
_SANDBOX_METER_ALLOWED_NAMES = frozenset({
    "sandbox_admit_on_console", "sandbox_record_on_console",
    "sandbox_meter_credential", "ConsoleSandboxUnavailable",
})

#: The ONLY names ``routes/admin/organization.py`` may read from
#: ``console_resolve``: the rename client and the wiring question. The mirror
#: asks ``is_wired`` first, so an unwired box makes no call and logs nothing.
_RENAME_ALLOWED_NAMES = frozenset({"rename_org_on_console", "is_wired"})

#: The ONLY names ``routes/admin/usage.py`` may read from ``console_resolve``:
#: the billing read, its outage type and the wiring question (ORG-USAGE-1).
_USAGE_REPORT_ALLOWED_NAMES = frozenset(
    {"billing_read_on_console", "ConsoleBillingUnavailable", "is_wired"}
)

#: The ONLY names ``acb_llm/decide.py`` may read from ``console_resolve``.
_DECIDE_ALLOWED_NAMES = frozenset({"decide_on_console", "ConsoleRouterUnavailable"})

#: The ONLY names ``acb_stt/gate.py`` may read from ``console_resolve``.
_SPEECH_GATE_ALLOWED_NAMES = frozenset({"ai_allowed_on_console", "router_is_wired"})

#: The ONLY name ``kb_index/embed.py`` may read from ``console_resolve``.
_EMBED_ALLOWED_NAMES = frozenset({"embeddings_on_console"})

#: The ONLY names ``routes/chat_transcribe.py`` may read from
#: ``console_resolve``: the transcribe client and its outage type.
_TRANSCRIBE_ALLOWED_NAMES = frozenset({"transcribe_on_console", "ConsoleRouterUnavailable"})

#: The ONLY names ``routes/billing.py`` may read from ``console_resolve``: the
#: billing READ client, the three CHECKOUT clients (H-152's second half), their
#: outage type, the wiring question and the refusal prefix it reads a
#: capability 403 by. No seat write, no resolve.
#:
#: ⚠️ The checkout clients allocate no seat through ``resolve_for_signin``. A
#: redeemed code can grant seats through the Console's ``payments.fulfil``;
#: that is the ONE edge the Console's own transitive fence permits
#: (``test_the_checkout_doors_reach_no_grant_writer_but_redeem``), and the
#: code is the operator's pre-authorization, not this box's.
#:
#: ``ask_credits_on_console`` (task 7139) records that a person asks for credits.
#: It grants nothing, charges nothing and allocates no seat.
_BILLING_ALLOWED_NAMES = frozenset({
    "ask_credits_on_console",
    "billing_read_on_console",
    "create_order_on_console",
    "read_order_on_console",
    "redeem_code_on_console",
    "ConsoleBillingUnavailable",
    "CAPABILITY_REFUSAL_PREFIX",
    "is_wired",
})


def _console_resolve_names(tree: ast.AST) -> tuple[set[str], set[str]]:
    """Every name a module reads from ``console_resolve``, aliases resolved.

    Returns ``(attributes read off the module, names imported from it)``.
    It follows the name each import BINDS, so ``from acb_auth import
    console_resolve as cr`` then ``cr.x`` is seen, and so is the dotted
    ``acb_auth.console_resolve.x`` after a bare ``import``.
    """
    module_aliases: set[str] = set()
    dotted = False
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0:
            if node.module == "acb_auth.console_resolve":
                imported.update(a.name for a in node.names)
            elif node.module == "acb_auth":
                module_aliases.update(
                    a.asname or a.name for a in node.names
                    if a.name == "console_resolve"
                )
        elif isinstance(node, ast.Import):
            for a in node.names:
                if a.name == "acb_auth.console_resolve":
                    if a.asname:
                        module_aliases.add(a.asname)
                    else:
                        dotted = True

    used: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Attribute):
            continue
        base = node.value
        aliased = isinstance(base, ast.Name) and base.id in module_aliases
        spelled_out = (
            dotted
            and isinstance(base, ast.Attribute)
            and base.attr == "console_resolve"
            and isinstance(base.value, ast.Name)
            and base.value.id == "acb_auth"
        )
        if aliased or spelled_out:
            used.add(node.attr)
    return used, imported


def test_the_alias_resolver_sees_every_spelling() -> None:
    """The narrowing test is only as good as this resolver, so it is shown
    each spelling that must not slip past it."""
    for src, expected in (
        ("from acb_auth import console_resolve\nconsole_resolve.a", {"a"}),
        ("from acb_auth import console_resolve as cr\ncr.b", {"b"}),
        ("import acb_auth.console_resolve as cr\ncr.c", {"c"}),
        ("import acb_auth.console_resolve\nacb_auth.console_resolve.d", {"d"}),
        ("from acb_auth.console_resolve import e as x", {"e"}),
    ):
        used, imported = _console_resolve_names(ast.parse(src))
        assert used | imported == expected, src


def test_the_decide_facade_touches_only_the_decide_client() -> None:
    """``acb_llm/decide.py`` is on the list for TWO names, and this pins them.

    The list admits the FILE. This admits only the decide client and its
    outage exception, so a later edit cannot call ``resolve_for_signin`` or a
    seat write from the facade.
    """
    used, imported = _console_resolve_names(_tree(_REPO / _THE_DECIDE_CALLER))
    assert used or imported, "the facade no longer reaches console_resolve"
    assert (used | imported) <= _DECIDE_ALLOWED_NAMES, (
        f"acb_llm/decide.py reads {sorted((used | imported) - _DECIDE_ALLOWED_NAMES)} "
        "from console_resolve. It may read only the decide client and its "
        "outage exception."
    )


def test_the_speech_gate_touches_only_its_question() -> None:
    """The list admits the FILE. This admits only the question and the wiring check."""
    used, imported = _console_resolve_names(_tree(_REPO / _THE_SPEECH_GATE_CALLER))
    assert used, "the gate no longer reaches console_resolve"
    assert (used | imported) <= _SPEECH_GATE_ALLOWED_NAMES


def test_the_embed_door_touches_only_the_embed_client() -> None:
    """``kb_index/embed.py`` is on the list for ONE name, and this pins it.

    The list admits the FILE. This admits only the embeddings client, so a
    later edit cannot call ``resolve_for_signin`` or a seat write from the
    index.
    """
    used, imported = _console_resolve_names(_tree(_REPO / _THE_EMBED_CALLER))
    assert used or imported, "the embed door no longer reaches console_resolve"
    assert (used | imported) <= _EMBED_ALLOWED_NAMES, (
        f"kb_index/embed.py reads {sorted((used | imported) - _EMBED_ALLOWED_NAMES)} "
        "from console_resolve. It may read only the embeddings client."
    )


def test_the_voice_route_touches_only_the_transcribe_client() -> None:
    """``routes/chat_transcribe.py`` is on the list for TWO names (VOX-1).

    The list admits the FILE. This admits only the transcribe client and its
    outage type, so a later edit cannot reach a seat write or the resolve.
    """
    used, imported = _console_resolve_names(_tree(_REPO / _THE_TRANSCRIBE_CALLER))
    assert used or imported, "the voice route no longer reaches console_resolve"
    assert (used | imported) <= _TRANSCRIBE_ALLOWED_NAMES, (
        f"routes/chat_transcribe.py reads "
        f"{sorted((used | imported) - _TRANSCRIBE_ALLOWED_NAMES)} from "
        f"console_resolve, beyond {sorted(_TRANSCRIBE_ALLOWED_NAMES)}"
    )


def test_the_voice_notes_touch_only_the_transcribe_client() -> None:
    """``gateway/voice_words.py`` is on the list for TWO names (TC-8b, FILES-5b):
    the transcribe client and the wiring question that a caller asks before it
    wants any audio."""
    used, imported = _console_resolve_names(_tree(_REPO / _THE_VOICE_NOTE_CALLER))
    assert (used | imported) == {"transcribe_on_console", "router_is_wired"}


def test_the_landing_touches_only_the_resolve() -> None:
    """``acb_auth/landing.py`` is on the list for FIVE names (SGN-1, SGN-7)."""
    used, imported = _console_resolve_names(_tree(_REPO / _THE_LANDING_CALLER))
    assert (used | imported) == {
        "CONSOLE_UNAVAILABLE", "SEAT_WAITING", "ResolveDecision", "is_wired",
        "resolve_for_signin",
    }


def test_the_join_touches_only_its_door() -> None:
    """Neither file of the join may reach the resolve, which allocates a seat."""
    used, imported = _console_resolve_names(_tree(_REPO / _THE_JOIN_CALLER))
    assert (used | imported) == {
        "DomainJoinResult", "is_wired", "join_by_domain_on_console",
    }
    used, imported = _console_resolve_names(_tree(_REPO / _THE_JOIN_PRESS))
    assert (used | imported) == {"CONSOLE_UNAVAILABLE", "SEAT_WAITING"}


def test_the_join_door_has_one_caller() -> None:
    """One file calls the Console door for a join, so one file limits the calls."""
    callers = sorted(
        str(p.relative_to(_REPO)).replace("\\", "/")
        for p in _python_files()
        if "join_by_domain_on_console" in p.read_text(encoding="utf-8")
    )
    assert callers == sorted([_RESOLVE_CLIENT, _THE_JOIN_CALLER])


def test_the_operator_door_touches_only_the_placed_org() -> None:
    """``routes/operator.py`` is on the list for FIVE names: the read of one
    placed org, its create and their outage type (SGN-8), and the redeem of an
    operator ticket with its outage type (OPC-ID-6). So a later edit cannot
    reach a seat write, the resolve or the sweep from an operator act."""
    used, imported = _console_resolve_names(_tree(_REPO / _THE_OPERATOR_DOOR_CALLER))
    assert (used | imported) == {
        "ConsoleProvisionUnavailable", "create_placed_org", "placed_org",
        "ConsoleTicketUnavailable", "redeem_ticket_on_console",
    }


def test_the_landing_has_one_caller() -> None:
    """``resolve_landing`` may allocate a seat, so only the completion of a
    sign-in may call it (SGN-1). Every other file of the scan stays off it."""
    callers = sorted(
        str(p.relative_to(_REPO)).replace("\\", "/")
        for p in _python_files()
        if "resolve_landing" in p.read_text(encoding="utf-8")
    )
    assert callers == sorted([_THE_ONE_CALLER, _THE_LANDING_CALLER])


def test_the_headless_meter_touches_only_the_run_spend_client() -> None:
    """``jobs/headless_turn.py`` is on the list for TWO names (AUTO-8b-2d).

    The list admits the FILE. This admits only the run spend read and its
    outage type, so a later edit cannot reach a seat write or the resolve
    from the job worker.
    """
    used, imported = _console_resolve_names(_tree(_REPO / _THE_RUN_SPEND_CALLER))
    assert used or imported, "the headless meter no longer reaches console_resolve"
    assert (used | imported) <= _RUN_SPEND_ALLOWED_NAMES, (
        f"jobs/headless_turn.py reads "
        f"{sorted((used | imported) - _RUN_SPEND_ALLOWED_NAMES)} from "
        f"console_resolve, beyond {sorted(_RUN_SPEND_ALLOWED_NAMES)}"
    )


def test_the_stop_step_touches_only_its_notice() -> None:
    used, imported = _console_resolve_names(_tree(_REPO / _THE_STOP_CALLER))
    assert used | imported == {"serving_stops_on_console"}


def test_the_vendor_alert_touches_only_its_read() -> None:
    """``provider_alerts.py`` is on the list for TWO names (AO-2).

    The list admits the FILE. This admits only the vendor alert read and its
    outage type, so a later edit cannot reach a seat write or the resolve
    from the job worker.
    """
    used, imported = _console_resolve_names(_tree(_REPO / _THE_PROVIDER_ALERT_CALLER))
    assert used or imported, "the vendor alert no longer reaches console_resolve"
    assert (used | imported) <= _PROVIDER_ALERT_ALLOWED_NAMES, (
        f"provider_alerts.py reads "
        f"{sorted((used | imported) - _PROVIDER_ALERT_ALLOWED_NAMES)} from "
        f"console_resolve, beyond {sorted(_PROVIDER_ALERT_ALLOWED_NAMES)}"
    )


def test_the_usage_push_touches_only_its_doors() -> None:
    """The list admits the FILE. This admits only the two doors of USG-3 and their
    three outage types, so a later edit cannot reach a seat write or the resolve."""
    used, imported = _console_resolve_names(_tree(_REPO / _THE_USAGE_PUSH_CALLER))
    assert (used | imported) == _USAGE_PUSH_ALLOWED_NAMES


def test_the_sandbox_meter_touches_only_its_doors() -> None:
    """``acb_skills/sandbox_meter.py`` is on the list for FOUR names (SBX-7b).

    The list admits the FILE. This admits only the two sandbox doors, the
    wiring question of the sandbox key and their outage type, so a later
    edit cannot reach a seat write, the resolve or the Router.
    """
    used, imported = _console_resolve_names(_tree(_REPO / _THE_SANDBOX_METER_CALLER))
    assert used or imported, "the sandbox meter no longer reaches console_resolve"
    assert (used | imported) <= _SANDBOX_METER_ALLOWED_NAMES, (
        f"sandbox_meter.py reads "
        f"{sorted((used | imported) - _SANDBOX_METER_ALLOWED_NAMES)} from "
        f"console_resolve, beyond {sorted(_SANDBOX_METER_ALLOWED_NAMES)}"
    )


def test_the_billing_proxy_touches_only_the_billing_read_client() -> None:
    """``routes/billing.py`` is on the list for SEVEN names, and this pins them.

    The list admits the FILE. This admits only the read client and what it
    needs to relay an answer, so a later edit cannot call
    ``resolve_for_signin`` or a seat write from the billing proxy.
    """
    used, imported = _console_resolve_names(_tree(_REPO / _THE_BILLING_CALLER))
    assert used or imported, "the billing proxy no longer reaches console_resolve"
    assert (used | imported) <= _BILLING_ALLOWED_NAMES, (
        f"routes/billing.py reads {sorted((used | imported) - _BILLING_ALLOWED_NAMES)} "
        "from console_resolve. It may read only the billing read client."
    )


def test_the_rename_mirror_touches_only_the_rename_client() -> None:
    """``routes/admin/organization.py`` is on the list for TWO names.

    The list admits the FILE. This admits only the rename client and the
    wiring question, so a later edit cannot call ``resolve_for_signin`` or a
    seat write from the rename route.
    """
    used, imported = _console_resolve_names(_tree(_REPO / _THE_RENAME_CALLER))
    assert used or imported, "the rename mirror no longer reaches console_resolve"
    assert (used | imported) <= _RENAME_ALLOWED_NAMES, (
        f"routes/admin/organization.py reads "
        f"{sorted((used | imported) - _RENAME_ALLOWED_NAMES)} from "
        "console_resolve. It may read only the rename client and is_wired."
    )


def test_the_usage_report_touches_only_the_billing_read() -> None:
    """``routes/admin/usage.py`` is on the list for THREE names (ORG-USAGE-1).

    The list admits the FILE. This admits only the billing read, its outage
    type and the wiring question, so a later edit cannot call
    ``resolve_for_signin`` or a seat write from the usage report.
    """
    used, imported = _console_resolve_names(_tree(_REPO / _THE_USAGE_REPORT_CALLER))
    assert used or imported, "the usage report no longer reaches console_resolve"
    assert (used | imported) <= _USAGE_REPORT_ALLOWED_NAMES, (
        f"routes/admin/usage.py reads "
        f"{sorted((used | imported) - _USAGE_REPORT_ALLOWED_NAMES)} from "
        f"console_resolve, beyond {sorted(_USAGE_REPORT_ALLOWED_NAMES)}"
    )


def _imports_console_resolve(path: Path) -> bool:
    for node in ast.walk(_tree(path)):
        if isinstance(node, ast.Import):
            if any(a.name == "acb_auth.console_resolve" for a in node.names):
                return True
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            if node.module == "acb_auth.console_resolve":
                return True
            if node.module == "acb_auth" and any(
                a.name == "console_resolve" for a in node.names
            ):
                return True
    return False


def test_resolve_is_reachable_only_from_the_signin_path() -> None:
    """``console_resolve`` has exactly EIGHT callers, and all are named here.

    A structural fence is preferred to an example one (R7): the failure is a
    second call site added later, which no runtime assertion sees until a
    customer's seat cap is exhausted.

    ⚠️ Grown ONE → TWO by CP-2c slice 2 (2026-08-20), TWO → THREE by WS-30
    SC-2a (2026-08-21) and THREE → FOUR by WS-31 CP-2f (2026-08-24):
    ``routes/signin.py`` (``resolve_for_signin``), ``routes/signup.py``
    (``provision_org_on_console``), ``routes/seats.py``
    (``assign_seat_on_console`` / ``release_seat_on_console`` — the admin-gated,
    capped ``seat_admin`` door, which allocates NO seat via ``resolve_for_signin``)
    and ``routes/admin/members.py`` (``invite_member_on_console`` — the
    ``member_admin`` door, which writes a membership row and likewise allocates
    NO seat). Those four are **session-email-only** routes.

    ⚠️ FOUR → FIVE by WS-31 CP-11 slice 3 (2026-08-27): ``routes/v1_compat.py``
    (``chat_completion_on_console`` — the AI Router hop). It is the one entry
    that names no person, because the organization is a property of the
    ``cc_live_`` credential and the route makes no tenant claim at all. The
    argument is written beside the name above.

    ⚠️ FIVE → SIX by the lifespan bootstrap (2026-09-15), SIX → SEVEN by
    H-171 (2026-09-23): ``acb_llm/routed.py`` (the in-product AI hop), and
    SEVEN → EIGHT by WS-31 CP-13c (2026-09-24): ``acb_llm/decide.py``
    (``decide_on_console``, the ``decide`` facade). Each argument is written
    beside its name above.

    ⚠️ The approve door, the billing proxy and, on 2026-10-17, CP-EMB's
    ``kb_index/embed.py`` (``embeddings_on_console``) took the list to
    ELEVEN. On 2026-10-27 CP-8's admin rename (``rename_org_on_console``)
    took it to TWELVE. Each argument is written beside its name above.

    What stays forbidden is unchanged: wiring any of them behind
    ``resolve_access`` (six callers, one a room fan-out) = farmable seat burn.
    A NINTH is the drift.

    ⚠️ It is deliberately paired with a frontend fence. This one alone is
    satisfied by a BFF that calls ``POST /signin/resolve`` from anywhere;
    ``signin.test.ts``'s *"resolve fires only from the signIn callback"* is
    what closes that half, because the chain crosses a language boundary.
    """
    assert (_REPO / _RESOLVE_CLIENT).exists(), (
        f"{_RESOLVE_CLIENT} moved — this fence is now vacuous"
    )
    for rel in _ALLOWED_CALLERS:
        assert (_REPO / rel).exists(), (
            f"{rel} moved — a named caller is gone, and a fence that pins "
            "'exactly these' to a missing file pins nothing"
        )

    callers = sorted(
        str(p.relative_to(_REPO)).replace("\\", "/")
        for p in _python_files()
        if _may_name(p, "console_resolve") and _imports_console_resolve(p)
    )
    assert callers == sorted(_ALLOWED_CALLERS), (
        f"console_resolve callers drifted: {callers}\n\n"
        "It allocates a SEAT (`resolve_for_signin`). Exactly eight sites may "
        "call it — the completion of a sign-in, the self-serve signup provision, "
        "the customer seat-admin write, the member-invite mirror, the CP-11 "
        "AI Router hop, the gateway lifespan's bootstrap loop, the H-171 "
        "in-product AI hop and the CP-13c `acb_llm.decide` facade. The last "
        "four allocate no seat and name no "
        "person. The first four each carry a provider-verified session email. "
        "Never `resolve_access` (six callers, "
        "one of them a fan-out over a room's participants), never "
        "`_with_resolved_access` (every authenticated request). "
        "customer_console.md §6 clause 11 · CP-2c slice 2 · WS-30 SC-2a · "
        "WS-31 CP-2f · CP-11 · CP-13c."
    )


#: The ONLY names ``gateway/main.py`` may import from ``console_resolve``: the
#: loop's start and its stop. Both are supervision, neither allocates a seat and
#: neither names a person.
_LIFESPAN_ALLOWED_NAMES = frozenset(
    {"start_console_bootstrap", "stop_console_bootstrap"}
)


def test_the_lifespan_importer_touches_only_the_bootstrap_seam():
    """``gateway/main.py`` is on the list for TWO names, and this pins them.

    The list above admits the FILE; this admits only the loop's start and stop.
    Without this pairing, adding ``main.py`` there would let a future edit call
    ``resolve_for_signin`` at startup — a seat allocated for nobody, on every
    boot, which is exactly the drift the list exists to catch.

    Startup is also the worst possible place for it: it runs before any request,
    so there is no session email to allocate against, and nothing in the
    lifespan's error isolation would make the mistake visible.

    ⚠️ **Widened ONE → TWO on 2026-09-15, additively and for a named reason.**
    The loop shipped with a start and no stop, so a pending task outlived its
    event loop and then blocked its own restart; ``stop_console_bootstrap`` is
    the repair, and every sibling loop in that file already has one. The set is
    enumerated rather than prefix-matched, so "anything starting with
    ``console_bootstrap``" cannot quietly become the rule.
    """
    tree = _tree(_REPO / _THE_LIFESPAN_CALLER)
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if "console_resolve" in node.module:
                imported.update(alias.name for alias in node.names)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if "console_resolve" in alias.name:
                    imported.add(alias.name)

    assert imported <= _LIFESPAN_ALLOWED_NAMES, (
        f"{_THE_LIFESPAN_CALLER} imports {sorted(imported)} from "
        "console_resolve. It is on the allowed-caller list for exactly "
        f"{sorted(_LIFESPAN_ALLOWED_NAMES)} — loop supervision, which allocates "
        "no seat and names no person. Anything else there is a new call site "
        "with no request behind it; `resolve_for_signin` in particular would "
        "burn a seat for nobody on every boot."
    )
    # Non-vacuity: the file must still import the two, so this is not passing
    # over a lifespan that stopped starting (or stopping) the loop at all.
    assert imported == _LIFESPAN_ALLOWED_NAMES, (
        f"{_THE_LIFESPAN_CALLER} imports {sorted(imported)} — the lifespan must "
        "BOTH start and stop the loop. A start with no stop is what left a task "
        "pending on a closed event loop, which then blocked its own restart."
    )


# ── Clause 6 / §6(j) — the box branches on the OUTCOME, never on a string ────

#: The Customer Console's org-lifecycle vocabulary. It belongs to ONE state
#: machine, ``customer_console.lifecycle``, and a tenant-side module that
#: compared against any of these words would be a second copy of that machine
#: spelled as an ``if`` — the exact thing §6(d) refuses.
_LIFECYCLE_WORDS = frozenset(
    {"trial", "active", "past_due", "suspended", "cancelled", "deleted"}
)

#: Scoped to the modules CP-2b OWNS rather than swept repo-wide, and the reason
#: is a real pre-existing hit rather than convenience:
#: ``gateway/routes/admin/members.py`` tests ``patch.status in ("suspended",
#: "removed")`` — that is ``org_membership.status``, a MEMBERSHIP status
#: (``invited|active|suspended|removed``, migration 159's CHECK), a different
#: vocabulary that happens to share two words. A repo-wide sweep would be red on
#: day one against correct code, and a fence that is red for the wrong reason
#: gets an exemption list, and an exemption list is where the real violation
#: eventually hides.
_CP2B_TENANT_MODULES: tuple[str, ...] = (
    _RESOLVE_CLIENT,
    _THE_ONE_CALLER,
    _THE_SIGNUP_CALLER,
    _THE_SEAT_CALLER,
    _THE_BILLING_CALLER,
)


def _docstring_ids(tree: ast.Module) -> set[int]:
    """Object ids of every docstring constant in *tree*.

    Excluded from the scan below on purpose: this module's own prose has to be
    able to EXPLAIN the rule — *"`deleted` is the only state that refuses
    sign-in"* — and a scan that read its own documentation as the violation
    would push the explanation out of the file, which is where the reason for
    a rule goes to die.
    """
    out: set[int] = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if not isinstance(
            node, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
        ) or not body:
            continue
        first = body[0]
        if (
            isinstance(first, ast.Expr)
            and isinstance(first.value, ast.Constant)
            and isinstance(first.value.value, str)
        ):
            out.add(id(first.value))
    return out


#: Identifiers that CONTAIN a lifecycle word without being one. The match below
#: is deliberately a SUBSTRING search — it catches prose, an f-string and a
#: comparison alike — and that reach costs one exemption: a wire field and a
#: column legitimately named after the trial.
#:
#: ⚠️ **Exempted by NAME, and stripped rather than allow-listed whole.** The
#: strings that carry these are SQL blobs and dict keys, so an exact-equality
#: exemption would not reach inside them. Removing the identifier first keeps
#: the fence live for every OTHER use in the same string: a statement that both
#: writes `registry_trial_ends_at` and compares a status to `'trial'` is still
#: caught, which an allow-list of whole constants would have missed.
#:
#: What stays forbidden is unchanged: this box stores and applies the CAPABILITY
#: BOOLEANS, and never decides from a status word (CP-2j, §6(d)).
_LIFECYCLE_WORD_EXEMPT_IDENTIFIERS = (
    "registry_trial_ends_at",
    "trial_ends_at",
)


def _without_exempt_identifiers(value: str) -> str:
    """*value* with the exempt identifiers removed. Longest first, so the
    prefixed column name is taken before the bare field it contains."""
    for identifier in _LIFECYCLE_WORD_EXEMPT_IDENTIFIERS:
        value = value.replace(identifier, "")
    return value


def test_the_deployment_never_branches_on_a_lifecycle_string() -> None:
    """No CP-2b tenant module carries a lifecycle state as a string constant.

    After §6(j) the branch inputs are (a) the HTTP status, (b)
    ``len(organizations)`` and (c) three booleans. ``registry_status``'s only
    reader anywhere is the word handed to refusal copy — never a comparison.

    Constants, not text: a module that never spells the word cannot compare
    against it, and it cannot build one to compare against either without an
    obvious contrivance. Docstrings are excluded so the rule can be argued in
    the file it binds.
    """
    offenders: list[str] = []
    for rel in _CP2B_TENANT_MODULES:
        path = _REPO / rel
        assert path.exists(), f"{rel} moved — this fence is now vacuous"
        tree = _tree(path)
        skip = _docstring_ids(tree)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Constant)
                and isinstance(node.value, str)
                and id(node) not in skip
            ):
                haystack = _without_exempt_identifiers(node.value)
                for word in sorted(_LIFECYCLE_WORDS):
                    if word in haystack:
                        offenders.append(f"{rel}:{node.lineno} → {word!r}")
    assert offenders == [], (
        "lifecycle state name(s) as string constants in CP-2b tenant code:\n  "
        + "\n  ".join(offenders)
        + "\n\nThe box stores and applies the CAPABILITY BOOLEANS. A "
          "deployment that reads a status word and decides is a second copy "
          "of customer_console.lifecycle written as an `if`; a deployment "
          "that reads `sign_in` cannot drift, because there is nothing to "
          "drift from. customer_console.md §6(d) / §6(j)."
    )
