"""The AI Router — tier resolution and provider pass-through (CP-4).

Spec: ``project-docs/specs/customer_console.md`` §4 · D32.1 / D32.7.

**This slice deliberately does not price anything.** It forwards, it counts, and
it writes a ``usage_event`` with ``billed_credits = 0``. The rate card is set in
CP-6, *after* a month of real per-organization burn exists — a rate card built on
estimates is one you change on customers who have already seen a number. The
sequencing is the point, not an omission.

Two things it establishes that everything downstream needs:

  * **The tier is the only vocabulary.** A caller names ``tier-balanced``; this
    module resolves it to a concrete model from the ``tier_binding`` table. A
    provider swap becomes one row here rather than a deploy to every customer
    deployment — which is the whole argument for a central Router (D32.7).
  * **The org comes from the key.** Usage is attributed to whoever the API key
    resolved to, never to anything in the request.

The provider call sits behind :data:`_PROVIDER_CALL` so the pass-through can be
tested without a provider account. That is not a testing convenience bolted on:
without it the only way to test the Router is to spend money at DeepSeek, which
means in practice nobody tests it.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hashlib
import json
import logging
import os
import re
from collections.abc import AsyncIterator, Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from typing import Any, NamedTuple

from sqlalchemy import text
from sqlalchemy.engine import Connection

from customer_console import litellm_fast, litellm_gemini4, vertex_identity
from customer_console.credits import RateCard, TierRate, UnpricedModel

_log = logging.getLogger(__name__)

__all__ = [
    "CHAT_TASK",
    "DEFAULT_SPEECH_MEDIA_TYPE",
    "SERVING_INVOCATIONS",
    "SSE_DONE",
    "TRANSCRIPTION_RESPONSE_FORMAT",
    "VISION_TASK",
    "VISION_TIER",
    "Credential",
    "ResolvedTier",
    "TierUnknown",
    "UnservableInvocation",
    "VisionUnbound",
    "call_provider",
    "decrypt_secret",
    "duration_seconds",
    "embedding_vectors",
    "encrypt_secret",
    "frame_of",
    "image_count",
    "litellm_target",
    "provider_credential",
    "reads_images",
    "relay_stream",
    "resolve_invocation",
    "resolve_rate_card",
    "resolve_tier",
    "resolve_tier_rate",
    "set_provider_call",
    "speech_audio",
    "tier_windows",
    "usage_from_frame",
    "usage_from_response",
    "vendor_cost_per_unit_usd",
    "vendor_cost_usd",
]


#: The task a caller declares when it sends an image (D-AI-2). Priced in
#: tokens, exactly like ``chat`` (`010_tasks_units_capabilities.sql`:46).
VISION_TASK = "vision"

#: The task a chat model serves. D-AI-2 reads this binding FIRST, because a
#: chat model that reads images costs one call and a second model costs two.
CHAT_TASK = "chat"

#: The tier that holds a dedicated image-reading model. §3.3 keeps it out of
#: the customer picker: no caller ever names it, and :func:`resolve_vision_chain`
#: is the only thing that resolves it.
VISION_TIER = "tier-vision"


class TierUnknown(Exception):
    """The requested tier has no binding.

    Raised rather than defaulted. ``_byok_default_model`` in the tenant
    orchestrator silently coerces an unknown model to ``tier-balanced`` and logs
    it; that was right for a personal application where the operator was the
    user, and it is wrong for a platform, where it hides a misconfigured agent
    behind a bill (D32.7).
    """


@dataclass(frozen=True)
class ResolvedTier:
    tier: str
    model: str
    #: Which task this binding serves. Resolution is two steps as of
    #: D60: (task, tier) -> model, then (model, task) -> invocation.
    task: str = "chat"
    #: Position in the fallback chain. 1 is the primary. Carried so the step
    #: that ANSWERS can be recorded as evidence (migration 013) — deriving it
    #: later by joining `tier_binding` history breaks the day a chain is
    #: re-bound, which is exactly when somebody reads the history.
    rank: int = 1


def resolve_tier(conn: Connection, tier: str, task: str = "chat") -> ResolvedTier:
    """Resolve a tier alias to the model currently bound to it.

    Picks the newest binding whose ``effective_from`` has passed, so a future
    dated row can be staged without taking effect — the same shape as
    ``seat_grant`` and ``model_rate_card``. Repricing and re-pointing are both
    "insert a row with a later date", never "edit the live one", so history
    stays reconstructable.

    ⚠️ **``rank ASC`` is the tiebreak, and it is load-bearing.** A tier holds
    an ordered CHAIN as of migration 011, and every step of one chain shares an
    ``effective_from``. Without the rank tiebreak this returns an arbitrary
    step — most often the wrong one, and only under the multi-step chains that
    are the whole point of the feature. This function returns the PRIMARY;
    :func:`resolve_chain` returns the whole thing.
    """
    row = conn.execute(
        text(
            """
            SELECT model FROM tier_binding
            WHERE tier = :tier AND task = :task
              -- 🔴 **The newest SET, then the primary within it** (H-178).
              -- This read used to take the newest ROW that had a model, with
              -- `ORDER BY effective_from DESC, rank ASC LIMIT 1`. That is the
              -- same answer while every row carries a model, and it is the
              -- WRONG answer once one does not: a tombstone would be skipped
              -- and the superseded binding would keep serving, so unbinding a
              -- tier would change nothing the Router does. Caught by
              -- `test_the_ROUTER_refuses_an_unbound_job_rather_than_serving_NULL`.
              AND effective_from = (
                  SELECT max(effective_from) FROM tier_binding
                  WHERE tier = :tier AND task = :task
                    AND effective_from <= now()
              )
              -- ⚠️ Applied AFTER the set is chosen, never before. Filtering
              -- first would let the subquery pick a set this row is not in.
              AND model IS NOT NULL
            ORDER BY rank ASC
            LIMIT 1
            """
        ),
        {"tier": tier, "task": task},
    ).first()
    if row is None:
        # ⚠️ An UNBOUND TASK IS A 400, never a coercion to the chat binding
        # (§6A.9 rule 2). Serving an image request from a text model is D32.7's
        # "silent coercion hides a misconfigured agent behind a bill" wearing
        # different clothes, and the customer gets a paragraph where they asked
        # for a picture.
        raise TierUnknown(f"no binding for tier {tier!r} on task {task!r}")
    return ResolvedTier(tier=tier, model=row[0], task=task)


def resolve_chain(conn: Connection, tier: str, task: str = "chat") -> list[ResolvedTier]:
    """Every model bound to this ``(task, tier)``, in the order to try them.

    🔴 **This is what a fallback IS.** The Router walks this list and stops at
    the first step that answers, so a provider being overloaded costs a retry
    instead of costing the customer their request.

    ⚠️ **One chain, one ``effective_from``.** The whole chain is written at a
    single timestamp (migration 011), so this takes the newest timestamp that
    has passed and then every row at it. Reading "the newest row per rank"
    instead would silently splice two different chains together — half of
    yesterday's and half of today's — which is a configuration nobody chose and
    nobody could reproduce from the audit trail.

    Raises:
        TierUnknown: nothing is bound. Same refusal as :func:`resolve_tier`,
            and for the same reason (§6A.9 rule 2): coercing an unbound task to
            the chat binding hides a misconfigured agent behind a bill.
    """
    rows = conn.execute(
        text(
            """
            SELECT model, rank FROM tier_binding
            WHERE tier = :tier AND task = :task
              -- ⚠️ The tombstone filter (H-178). The subquery below still
              -- picks the NEWEST set, so an unbound job selects that set and
              -- then keeps none of it — which is exactly "no chain".
              AND model IS NOT NULL
              AND effective_from = (
                  SELECT max(effective_from) FROM tier_binding
                  WHERE tier = :tier AND task = :task
                    AND effective_from <= now()
              )
            ORDER BY rank ASC
            """
        ),
        {"tier": tier, "task": task},
    ).all()
    if not rows:
        raise TierUnknown(f"no binding for tier {tier!r} on task {task!r}")
    return [ResolvedTier(tier=tier, model=r[0], task=task, rank=int(r[1])) for r in rows]


# ── The window of each tier (task 5883) ──────────────────────────────────────


def tier_windows(conn: Connection, task: str = CHAT_TASK) -> dict[str, dict[str, Any]]:
    """The live chain of each tier of *task*, and the window that fits all of it.

    Task 5883. The tenant side budgets a prompt against the window of a tier.
    It must not guess the model that serves the tier, because this Router picks
    the model from its own chain. So this function answers the question once,
    from the same chain that serves the call.

    For each tier, the answer holds:

    * ``models``: the live chain, in rank order. :func:`resolve_chain` reads
      it, so the newest set, the tombstone and a future date apply exactly as
      they apply when the Router serves.
    * ``context_window``: the LEAST ``model_profile.context_window`` over the
      chain. A failover step can serve the call, so the prompt must fit the
      smallest step. The whole chain counts, not only the first
      ``MAX_CHAIN_ATTEMPTS`` steps, because the walk drops a step with no key
      before it applies the cap.
    * ``max_output``: the least ``model_profile.max_output`` over the chain,
      or ``None`` when no step has one.
    * ``partial``: True when a step has no profile window. That step is left
      out of the minimum, and ``unprofiled`` names its model. The box then
      takes a safe window for it (``acb_llm.model_limits``), because the step
      can still serve the call.

    A tier with no known window at all is left out. A NULL window means that
    nobody told us (``012_model_profile.sql``), so it never reads as zero.
    Read only. One query lists the tiers, one per tier reads its chain, and
    one reads the profiles.
    """
    tiers = [
        str(r[0])
        for r in conn.execute(
            text("SELECT DISTINCT tier FROM tier_binding WHERE task = :task ORDER BY tier"),
            {"task": task},
        ).all()
    ]
    chains: dict[str, list[str]] = {}
    for tier in tiers:
        try:
            chains[tier] = [step.model for step in resolve_chain(conn, tier, task)]
        except TierUnknown:
            # Unbound now (a tombstone), or bound only from a future date.
            continue
    models = sorted({m for chain in chains.values() for m in chain})
    profiles: dict[str, tuple[int | None, int | None]] = {}
    if models:
        for model, window, output in conn.execute(
            text(
                "SELECT model, context_window, max_output FROM model_profile "
                "WHERE model = ANY(:models)"
            ),
            {"models": models},
        ).all():
            profiles[str(model)] = (window, output)
    out: dict[str, dict[str, Any]] = {}
    for tier, chain in chains.items():
        windows = [profiles.get(m, (None, None))[0] for m in chain]
        outputs = [profiles.get(m, (None, None))[1] for m in chain]
        known = [int(w) for w in windows if w]
        if not known:
            continue
        known_out = [int(o) for o in outputs if o]
        out[tier] = {
            "models": chain,
            "context_window": min(known),
            "max_output": min(known_out) if known_out else None,
            "partial": len(known) < len(chain),
            "unprofiled": [m for m, w in zip(chain, windows, strict=True) if not w],
        }
    return out


# ── D-AI-2: an image follows the chat model when it can (§3.2) ──────────────


class VisionUnbound(Exception):
    """Both halves of the image wall are down at once (§3.2 step 4).

    The chosen tier has a chat model that does not read images, AND nothing
    binds :data:`VISION_TIER`. So no model in the system can see the image.

    ⚠️ **A separate class from :class:`TierUnknown` because the SENTENCE
    differs.** The route answers 400 either way, and the customer must be told
    WHICH half to fix — a tier that binds nothing at all is a different repair
    from a tier whose chat model is text-only. The refusal SLUG stays
    ``tier_unknown`` (`020_usage_refusal.sql`'s CHECK closes the vocabulary at
    three), because the wording of an HTTP detail and the slug the meter
    records are two different things.
    """


def reads_images(conn: Connection, model: str) -> bool:
    """Does this model read an image itself? ``model_profile.reads_images``.

    🔴 **ONE source for the flag** (§3.2). ``model_capability`` holds no
    ``vision`` row for any model, so a capability read answers nothing, and two
    sources for one fact is how the two start to disagree.

    A model with NO profile row answers FALSE. Nobody has told us the model
    reads images, and D-AI-2 then routes the image to a model that certainly
    does rather than to one that may drop it in silence.
    """
    row = conn.execute(
        text("SELECT reads_images FROM model_profile WHERE model = :m"),
        {"m": model},
    ).first()
    return bool(row and row[0])


def _models_that_read_images(conn: Connection, models: Sequence[str]) -> set[str]:
    """The subset of *models* that reads an image, in ONE query.

    🔴 **The chain resolves on the serving path, and inside the serving
    transaction.** :func:`reads_images` answers for one model, so a filter
    built on it runs one single-row SELECT per step. Measured on a five-step
    chain: the resolve cost 7 queries before this helper and costs 3 after it.
    The schema puts no ceiling on chain length, and ``MAX_CHAIN_ATTEMPTS`` caps
    the WALK rather than the resolve, so that cost grows with the chain an
    operator binds.

    ⚠️ **Three states read the same, and they must.** A model with no
    ``model_profile`` row is absent from the result. A SQL NULL flag fails
    ``AND reads_images``. A FALSE flag fails it too. All three mean *does not
    see*, exactly as :func:`reads_images` answers for one model.

    ⚠️ **This function is the ONE reader on the serving path, and
    :func:`reads_images` has NO caller today** (measured 2026-08-31, whole
    tree, source and tests). The single-model form stays in ``__all__`` for a
    caller that holds exactly one model. Such a caller reads the flag through
    this module, and it writes no second SELECT against ``model_profile``.
    This is the set form of the same question, and never a second source for
    the flag.
    """
    wanted = list(models)
    if not wanted:
        return set()
    rows = conn.execute(
        text("SELECT model FROM model_profile WHERE model = ANY(:models) AND reads_images"),
        {"models": wanted},
    ).all()
    return {r[0] for r in rows}


def resolve_vision_chain(conn: Connection, tier: str) -> list[ResolvedTier]:
    """Which chain serves a ``task: vision`` call on *tier* (D-AI-2, §3.2).

    🔴 **Nothing here reads the payload.** The CALLER declares the task (G-3,
    D61). This function takes a tier slug and a connection, and it never sees
    ``messages`` — inferring the task from an ``image_url`` part is exactly the
    inference D32.7 is hostile to.

    🔴 **A TIER THAT BINDS THE DECLARED TASK SERVES IT DIRECTLY** (§3.2 step
    0.5). The image rule runs only for a tier that does not. This is the first
    read below, and it is not an optimisation: a caller that names
    :data:`VISION_TIER` itself, or any second vision tier an operator adds,
    binds ``vision`` and binds no ``chat`` model at all. Reading the chat
    binding first told that caller *"no binding for tier 'tier-vision' on task
    'vision'"*, which is FALSE — the binding it names is right there. Measured
    on 2026-08-31, and it was a 200 before this slice.

    Three answers, and the money is the reason for the second one:

    1. The chosen tier's own ``vision`` chain, when the tier binds one. The
       call bills (chosen tier, ``vision``), exactly as it did before D-AI-2.
    2. The chosen tier's CHAT chain, FILTERED to the steps that set
       ``reads_images``. One model answers, and the call bills the (chosen
       tier, ``chat``) pair. A second call to a vision model would cost a
       second call.
    3. The :data:`VISION_TIER` chain otherwise, billing (``tier-vision``,
       ``vision``). This is a capability LIFT and not a degradation, so §6A.9
       rule 1 does not forbid it: the tier the customer picked does not drop,
       and every chat turn beside it stays where it was.

    🔴 **A BLIND STEP NEVER ENTERS THE LIFT CHAIN** (§3.2 step 3b, D16). The
    flag is read on EVERY step of the chat chain, and a step that clears it is
    dropped. An empty result falls to :data:`VISION_TIER`, exactly as a chain
    whose every step clears the flag does. ONE query answers for the whole
    chain (:func:`_models_that_read_images`), because this resolves on the
    serving path and a per-step read cost one query per rank.

    ⚠️ **The rank-1 read was a shipped wrong answer, and this is the repair.**
    Rank 1 reads images, rank 1 fails, and the walk moves to a blind rank 2.
    That model then answers about a picture it never saw, with a confident 200.
    The route also drops every step it holds no key for, so an UNKEYED rank 1
    made the blind rank 2 the FIRST step, with nothing having failed. A wrong
    answer is worse than a refusal, which is the whole reason §3.2 step 4
    refuses rather than serving.

    ⚠️ **The fall is a RESOLUTION act, and never a failover act.** This
    function picks the chain before the walk starts. A step that fails at
    runtime therefore falls to the next SEEING step and to nothing else. A
    chain that spliced two tiers together would bill two pairs out of one walk,
    and §3.2 records no decision on that.

    Raises:
        TierUnknown: the chosen tier binds neither ``vision`` nor ``chat``
            (§3.2 step 0). The caller answers this with the wall it already
            had, unchanged.
        VisionUnbound: no step of the chat chain reads an image, and nothing
            binds :data:`VISION_TIER`. Both halves are down, and the sentence
            names both. The wording stays singular *"the chat model for tier
            <slug>"*, because §3.2 step 4 fixes it word for word.
    """
    try:
        return resolve_chain(conn, tier, VISION_TASK)
    except TierUnknown:
        # The tier serves no vision task of its own, so D-AI-2 decides. Handled
        # here rather than re-raised, because the chat binding below may still
        # answer and a `raise` would end the resolution on a wall that is not
        # yet a wall.
        pass
    chat_chain = resolve_chain(conn, tier, CHAT_TASK)
    # ONE query for the whole chain, and the comprehension keeps the RANK
    # order. The result is a SUBSEQUENCE of the chain, which is what makes
    # `served_rank` true — `ResolvedTier.rank` comes off the column and never
    # off a list index.
    sees = _models_that_read_images(conn, [s.model for s in chat_chain])
    seeing = [s for s in chat_chain if s.model in sees]
    if seeing:
        return seeing
    try:
        return resolve_chain(conn, VISION_TIER, VISION_TASK)
    except TierUnknown as unbound:
        raise VisionUnbound(
            f"no vision model is bound; the chat model for tier {tier} does not read images"
        ) from unbound


# ── The rate card (CP-6) ────────────────────────────────────────────────────


def resolve_rate_card(conn: Connection, model: str, task: str = "chat") -> RateCard:
    """The rate card in force for one model, as of now.

    Deliberately the same shape as :func:`resolve_tier`: newest row whose
    ``effective_from`` has passed. Repricing is *"insert a row with a later
    date"*, never *"edit the live one"*, so a past invoice is never recomputed
    against today's card — rating happens once, at write time.

    Raises:
        UnpricedModel: no row is in effect for this model. Refusing is the
            point (see :class:`customer_console.credits.UnpricedModel`): a model
            the card does not price is an operational mistake, and billing it
            confidently as free looks like revenue working while the margin
            leaks. The *caller* on the metering path downgrades this to "bill
            zero, loudly" — because a metering failure must never fail a
            completion — but the decision is made there, visibly, not hidden
            here behind a default of zero.
    """
    row = conn.execute(
        text(
            """
            SELECT input_credits_per_1k, output_credits_per_1k,
                   cached_input_credits_per_1k,
                   unit, credits_per_unit, pricing_mode
            FROM model_rate_card
            WHERE model = :model AND task = :task AND effective_from <= now()
            ORDER BY effective_from DESC
            LIMIT 1
            """
        ),
        {"model": model, "task": task},
    ).first()
    if row is None:
        raise UnpricedModel(
            f"{model!r} has no rate-card row in effect for task {task!r}; "
            "refusing to bill it as free"
        )
    return RateCard(
        model=model,
        # ⚠️ `model_rate_card` gains NO per-million columns and never will.
        # D67.2 retired it as a billing input and the table stays only so a
        # past invoice reads back (R6). So this converts on the way out, and
        # the domain object carries ONE scale whichever card it came from —
        # which is the property that lets `rate_call` price either without
        # knowing which it holds.
        input_per_1m=_per_1m(None, row[0]),
        output_per_1m=_per_1m(None, row[1]),
        cached_input_per_1m=_per_1m(None, row[2]),
        task=task,
        unit=row[3],
        credits_per_unit=row[4],
        pricing_mode=row[5],
    )


#: The scale the per-thousand columns are multiplied by to reach per million.
#: Named once, because a bare 1000 appearing twice is how the two copies
#: eventually disagree.
_PER_1K_TO_PER_1M = Decimal(1000)


def _per_1m(per_1m: Decimal | None, per_1k: Decimal | None) -> Decimal:
    """The per-million rate, from either column. Migration 025, release one.

    🔴 **The per-million column wins whenever it holds a number**, and the
    per-thousand column is the fallback for a row written before 024 applied,
    or by a service that has not restarted yet.

    ⚠️ **Zero is a NUMBER and must not fall through.** ``or`` would treat a
    legitimate zero rate — an absorbed task, a free tier — as missing and
    silently reach for the other column. The explicit ``is None`` is the whole
    difference, and `test_customer_console_tier_pricing.py` pins it.

    Both absent answers zero rather than raising: `pricing_mode` already
    decides whether a card may be billed at all, and a second refusal here
    would fire on the `absorbed` rows D19.2 puts there on purpose.
    """
    if per_1m is not None:
        return per_1m
    if per_1k is not None:
        return per_1k * _PER_1K_TO_PER_1M
    return Decimal(0)


def resolve_tier_rate(conn: Connection, tier: str, task: str) -> TierRate:
    """The TIER rate card in force, as of now — what the customer pays (D67).

    Same idiom as :func:`resolve_rate_card`, re-keyed: newest row whose
    ``effective_from`` has passed. The customer's price is keyed on the tier
    they PICKED, never on the model that served them, so a failover moves our
    cost and not their bill.

    Raises:
        UnpricedModel: no row is in effect for this (tier, task). The
            metering caller downgrades this to "bill zero, loudly" — a
            completion the customer already has must never fail on rating.
    """
    row = conn.execute(
        text(
            """
            SELECT unit, credits_per_unit, pricing_mode,
                   input_credits_per_1m, output_credits_per_1m,
                   cached_input_credits_per_1m
            FROM tier_rate_card
            WHERE tier = :tier AND task = :task AND effective_from <= now()
            ORDER BY effective_from DESC
            LIMIT 1
            """
        ),
        {"tier": tier, "task": task},
    ).first()
    if row is None:
        raise UnpricedModel(
            f"tier {tier!r} has no rate-card row in effect for task "
            f"{task!r}; refusing to bill it as free"
        )
    return TierRate(
        tier=tier,
        # 🔴 Per MILLION, and there is no per-thousand column left to fall back
        # to — migration 030 dropped them. The fallback existed for the window
        # in which new code could meet the old schema, and release one closed
        # it.
        #
        # ⚠️ `_per_1m` still normalises NULL to zero. A row that predates the
        # backfill would otherwise rate as NULL and bill zero in silence, which
        # is the shape slice 1 exists to stop.
        input_per_1m=_per_1m(row[3], None),
        output_per_1m=_per_1m(row[4], None),
        cached_input_per_1m=_per_1m(row[5], None),
        task=task,
        unit=row[0],
        credits_per_unit=row[1],
        pricing_mode=row[2],
    )


def resolve_invocation(conn: Connection, model: str, task: str) -> str:
    """Which provider verb serves this ``(model, task)``. D60 step two.

    Replaces ``_STT_TIER_IDS: frozenset({"stt"})`` in ``acb_llm/client.py``,
    which meant ``tier-image`` would be handed to ``acompletion`` and rejected
    by the provider (D60.2). A frozenset cannot grow a row.

    ⚠️ **Capability is not availability** (§6A.9 rule 3). This answers what the
    model CAN do. ``tier_binding`` decides what we USE it for, and the gap
    between the two is the operator's most valuable view.

    Raises:
        TierUnknown: the pair has no capability row. Refusing is the point —
            guessing ``acompletion`` is how audio reaches a chat endpoint.
    """
    row = conn.execute(
        text(
            """
            SELECT invocation FROM model_capability
            WHERE model = :model AND task = :task
            """
        ),
        {"model": model, "task": task},
    ).first()
    if row is None:
        raise TierUnknown(f"{model!r} declares no capability for task {task!r}")
    return row[0]


# ── Provider credentials ────────────────────────────────────────────────────


def _fernet():
    from cryptography.fernet import Fernet

    raw = os.environ.get("CUSTOMER_CONSOLE_ENCRYPTION_KEY", "").strip()
    if not raw:
        raise RuntimeError(
            "CUSTOMER_CONSOLE_ENCRYPTION_KEY is not set. Provider secrets are "
            "encrypted at rest and there is deliberately no default — a default "
            "key is the same as no encryption, while looking like encryption."
        )
    # Derive a valid Fernet key from an arbitrary-length secret, so operators
    # are not required to generate base64 of exactly 32 bytes by hand.
    return Fernet(base64.urlsafe_b64encode(hashlib.sha256(raw.encode()).digest()))


def encrypt_secret(plaintext: str) -> str:
    return _fernet().encrypt(plaintext.encode()).decode()


def decrypt_secret(ciphertext: str) -> str:
    return _fernet().decrypt(ciphertext.encode()).decode()


class Credential(NamedTuple):
    """One resolved provider credential, and WHOSE account it is.

    ⚠️ A NamedTuple rather than a dataclass so the callers that index
    ``cred[0]``/``cred[1]`` (several tests, and the previous tuple shape)
    keep working. New code reads the names.
    """

    secret: str
    api_base: str | None
    #: TRUE when the row is the ORGANIZATION'S own vendor account. §3.4: such
    #: a call is metered but billed zero, and our provider cost for it is
    #: zero — we paid the vendor nothing. The rater cannot honour either rule
    #: without this bit, which is why it travels WITH the secret rather than
    #: being re-derived at metering time from a table that may have rotated.
    byok: bool


def provider_credential(
    conn: Connection, *, provider: str, org_id: str | None = None
) -> Credential | None:
    """The live credential for a provider, with whose account it is.

    Prefers the organization's OWN credential when it has one — that is BYOK
    (§3.4): a customer insisting on their own provider account is metered but
    not charged for tokens, which also caps our exposure on the largest
    accounts. Falls back to the platform's account (``organization_id IS NULL``).

    ⚠️ **Vertex has no key** (AROH-4). While its setting is on, the machine's
    Google identity signs the call, so the answer holds an empty secret and
    the account is ours. A platform row is not read.

    🔴 **An organization's own row stops the machine's identity.** That
    organization chose to pay Google itself, so the call must not bill our
    project. The answer is None, so the chain skips the step, and one warning
    names the vendor and the organization. It never names a secret.
    """
    if provider in vertex_identity.machine_identity_vendors():
        if org_id is not None and _has_own_credential(conn, provider=provider, org_id=org_id):
            _log.warning(
                "router.vertex_byok_skipped",
                extra={"vendor": provider, "organization_id": org_id},
            )
            return None
        return Credential("", None, False)
    row = conn.execute(
        text(
            """
            SELECT secret_enc, api_base, organization_id IS NOT NULL
            FROM provider_credential
            WHERE provider = :provider AND revoked_at IS NULL
              AND (organization_id = CAST(:org AS uuid) OR organization_id IS NULL)
            ORDER BY organization_id NULLS LAST
            LIMIT 1
            """
        ),
        {"provider": provider, "org": org_id},
    ).first()
    if row is None:
        return None
    return Credential(decrypt_secret(row[0]), row[1], bool(row[2]))


def _has_own_credential(conn: Connection, *, provider: str, org_id: str) -> bool:
    """True when the organization holds a live row of its own for *provider*."""
    row = conn.execute(
        text(
            """
            SELECT 1
            FROM provider_credential
            WHERE provider = :provider AND revoked_at IS NULL
              AND organization_id = CAST(:org AS uuid)
            LIMIT 1
            """
        ),
        {"provider": provider, "org": org_id},
    ).first()
    return row is not None


# ── The provider call, behind a seam ────────────────────────────────────────

ProviderCall = Callable[..., Awaitable[Any]]

#: The litellm verbs a SERVING route may dispatch to today.
#:
#: ⚠️ **Narrower than ``catalog.KNOWN_INVOCATIONS`` on purpose.** That set is
#: what an operator may WRITE into ``model_capability``. This one is what the
#: Router can CALL. A capability row may legally name a verb no route serves
#: yet — §6A.9 rule 3 says capability is not availability — and the gap must
#: raise here rather than reach litellm as an attribute nobody checked.
#:
#: 🔴 **``aimage_generation`` and ``aspeech`` joined on 2026-08-31** (§6A.10c
#: clause 9). Each one has a door now, so the Router may call it.
#:
#: 🔴 **``aembedding`` joined on 2026-10-17** (§6A.16, CP-EMB).
#: ``POST /v1/embeddings`` serves it on ``tier-embed``. The set now equals
#: ``KNOWN_INVOCATIONS``, and it must never hold a verb that set does not.
#:
#: 🔴 **``native_typesafe`` joined on 2026-09-23** (§6A.14 clause 5, CP-13a).
#: It is the first NATIVE value. ``POST /v1/decide`` serves it, and
#: :func:`_default_provider_call` sends it to ``handlers.NATIVE_HANDLERS``
#: and never to litellm.
#:
#: 🔴 **``native_sarvam`` joined on 2026-11-08** (VOX-2,
#: ``projects_ai_chat.md`` §31). ``POST /v1/audio/transcriptions`` serves it,
#: and it is the first native verb for ``transcribe``.
SERVING_INVOCATIONS = frozenset(
    {
        "acompletion",
        "atranscription",
        "aimage_generation",
        "aspeech",
        "aembedding",
        "native_typesafe",
        # CP-13h (2026-09-24): Jev through the AI/ML API reseller. The same
        # door and the same wire class, with a second instance.
        "native_aimlapi",
        # VOX-2 (2026-11-08): Sarvam speech to text, on the transcribe door.
        "native_sarvam",
        # VOX-6 (2026-11-08): AssemblyAI Sync speech to text, same door.
        "native_assemblyai",
        # Task 6347 (2026-12-15): Gemini on the decide door.
        "native_gemini",
        # Task 6360 (2026-12-16): the Gemini Decisions API, same door.
        "native_gemini_decisions",
    }
)

#: Every native handler name starts with this. A litellm verb never does.
NATIVE_PREFIX = "native_"

#: The verb a caller that names none gets. Every chat call made this exact
#: request before ``invocation`` existed, so the default keeps that path byte
#: for byte the same.
DEFAULT_INVOCATION = "acompletion"


class UnservableInvocation(Exception):
    """The capability row names a verb no route serves yet.

    Raised rather than defaulted to ``acompletion``. Guessing is how audio
    reaches a chat endpoint (D60.2), and the provider answers that with a
    charge and a paragraph.
    """


async def _litellm_call(**kwargs: Any) -> Any:
    """Send one call to litellm through the verb the capability row names.

    🔴 **``invocation`` is the Router's OWN instruction and never a provider
    parameter.** It is removed here, so litellm and the vendor behind it see
    exactly the keys the route built. ``resolve_invocation`` reads the name
    off ``model_capability`` (D60 step two), and the route passes it in.

    ⚠️ **The verb is looked up through an allowlist, not by free attribute
    access.** A capability row is operator-written data, and
    ``getattr(litellm, <anything>)`` on operator data is a way to call a
    function nobody reviewed.
    """
    import litellm

    # MOD-G4 (task 5552): Gemini 4 keeps its thought signatures on a tool turn.
    # Once per process, and a no-op on a litellm that already names Gemini 4.
    litellm_gemini4.apply()
    # Task 7072: an index for the preparation. The output is the same.
    litellm_fast.apply()
    invocation = kwargs.pop("invocation", DEFAULT_INVOCATION)
    # ⚠️ A native name is in SERVING_INVOCATIONS, and litellm holds no such
    # attribute. :func:`_default_provider_call` sends it elsewhere first, so
    # reaching here with one is a wiring bug. Refuse it by name.
    if invocation not in SERVING_INVOCATIONS or invocation.startswith(NATIVE_PREFIX):
        raise UnservableInvocation(
            f"no serving route calls {invocation!r}; this Router serves "
            f"{', '.join(sorted(SERVING_INVOCATIONS))}"
        )
    # AROH-4: a Vertex step is signed with the machine's identity. Every
    # other vendor's kwargs come back unchanged. The token is made fresh on a
    # thread first, so litellm never takes its loop-bound lock (review P1).
    kwargs = vertex_identity.signed_call(kwargs, invocation)
    await vertex_identity.fresh_token(kwargs)
    return await getattr(litellm, invocation)(**kwargs)


async def _default_provider_call(**kwargs: Any) -> Any:
    """The provider call production makes. It picks the family by the verb.

    🔴 **The native dispatch lives HERE, inside ``_PROVIDER_CALL[0]``, and
    never in front of :func:`call_provider`** (§6A.14 CP-13a artefact 5). A
    test fake set by :func:`set_provider_call` replaces this whole function,
    so the fake still sees every call — the native ones included. A dispatch
    in front of the seam would send a native call past the fake and on to a
    real vendor.

    A ``native_*`` verb goes to its handler in ``handlers.NATIVE_HANDLERS``.
    Every other verb goes to :func:`_litellm_call`, exactly as before. The
    transcribe door sends ``native_sarvam`` here too (VOX-2), with a
    ``TranscribePayload`` in place of the litellm kwargs.
    """
    invocation = kwargs.get("invocation", DEFAULT_INVOCATION)
    if isinstance(invocation, str) and invocation.startswith(NATIVE_PREFIX):
        # Imported here, because `handlers` imports `ExtractedUsage` from
        # this module.
        from customer_console import handlers

        return await handlers.call_native(**kwargs)
    return await _litellm_call(**kwargs)


_PROVIDER_CALL: list[ProviderCall] = [_default_provider_call]


def set_provider_call(fn: ProviderCall) -> None:
    """Swap the provider call. Tests use this; production never does."""
    _PROVIDER_CALL[0] = fn


async def call_provider(**kwargs: Any) -> Any:
    return await _PROVIDER_CALL[0](**kwargs)


# ── CP-EMB: a vendor litellm reaches through its OpenAI client (§6A.16) ─────

#: The litellm prefix of an OpenAI-shaped vendor host.
_OPENAI_PREFIX = "openai"


def litellm_target(model: str, api_base: str | None) -> tuple[str, str | None]:
    """The model id and the host litellm needs for one of OUR model ids.

    🔴 **ONE rewrite, for ONE vendor, and the embedding door is its only
    caller** (§6A.16 item 2). Our id ``aimlapi/text-embedding-3-small``
    names the credential with its prefix, because the Router splits on the
    first slash. litellm knows no ``aimlapi`` provider for embeddings. AI/ML
    API speaks the OpenAI shape, so litellm reaches it as
    ``openai/text-embedding-3-small`` at the AI/ML API host.

    ⚠️ **The host comes from ``handlers``, and nowhere else.** The decide
    handler already holds it. ``api_base`` on a credential row names the
    vendor HOST, as the decide handler reads it, so this adds ``/v1``.

    Every other model passes through unchanged, and so does its host.
    """
    from customer_console.handlers import AIMLAPI_API_BASE, AIMLAPI_PROVIDER

    prefix, _, rest = model.partition("/")
    if prefix != AIMLAPI_PROVIDER or not rest:
        return model, api_base
    host = (api_base or AIMLAPI_API_BASE).rstrip("/")
    if not host.endswith("/v1"):
        host = f"{host}/v1"
    return f"{_OPENAI_PREFIX}/{rest}", host


def embedding_vectors(response: Any, count: int) -> list[list[float]] | None:
    """The vectors of an embedding answer, in input order. Never raises.

    ``None`` means we cannot read the answer: no list, a count that is not
    ``count``, or an item with no list of numbers. Two shapes reach us.
    litellm answers an ``EmbeddingResponse`` whose ``data`` holds dicts, and
    the stub seam in the tests answers a plain dict.
    """

    def _get(obj: Any, key: str) -> Any:
        if isinstance(obj, dict):
            return obj.get(key)
        return getattr(obj, key, None)

    try:
        data = _get(response, "data")
        if isinstance(data, (str, bytes)) or not isinstance(data, Sequence):
            return None
        if len(data) != count:
            return None
        items: list[tuple[int, list[float]]] = []
        for position, item in enumerate(data):
            vector = _get(item, "embedding")
            if isinstance(vector, (str, bytes)) or not isinstance(vector, Sequence):
                return None
            index = _get(item, "index")
            items.append(
                (index if isinstance(index, int) else position, [float(x) for x in vector])
            )
        items.sort(key=lambda pair: pair[0])
        if [i for i, _ in items] != list(range(count)):
            return None
        return [vec for _, vec in items]
    except Exception:
        return None


# ── Usage extraction ────────────────────────────────────────────────────────


@dataclass(frozen=True)
class ExtractedUsage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cached_tokens: int = 0
    #: WHICH vendor convention reported ``cached_tokens``, or None when no
    #: cached count arrived. ``subset`` means the count sits INSIDE
    #: ``prompt_tokens`` (the OpenAI-compatible shape, read from
    #: ``prompt_tokens_details.cached_tokens``). ``sibling`` means it sits
    #: BESIDE them (the Anthropic shape, read from ``cache_read_input_tokens``).
    #:
    #: 🔴 **Recorded rather than acted on, on purpose.** The billing code
    #: subtracts, which is right for ``subset`` and wrong for ``sibling``.
    #: Re-normalising on a guess would bill wrong in the other direction, so
    #: `credit_pricing.md` §3 refuses the impossible case and stores this
    #: instead — the fleet gets MEASURED before anybody changes the arithmetic.
    cache_convention: str | None = None
    #: What the VENDOR said this call cost, in USD, or None when it said
    #: nothing. A MEASUREMENT, and it outranks anything we compute.
    #:
    #: 🔴 **Why reading it is worth a field.** :func:`vendor_cost_usd`
    #: multiplies our own recorded prices by tokens we counted, so it is only
    #: ever as fresh as the last ``model_profile`` edit. A vendor that reports
    #: its own charge removes that dependency for every call it answers — no
    #: price drift, no pricing window, no cache-convention arithmetic.
    #:
    #: ⚠️ **Decimal, converted through ``str``.** The provider hands litellm a
    #: float. ``Decimal(0.000075)`` carries the binary error into money maths
    #: and ``Decimal("0.000075")`` does not. ``feed.py`` states the same rule.
    vendor_reported_cost_usd: Decimal | None = None
    extra: dict[str, Any] = field(default_factory=dict)


def vendor_cost_usd(
    usage: ExtractedUsage,
    *,
    input_per_1m: Decimal | None,
    output_per_1m: Decimal | None,
    cached_per_1m: Decimal | None,
) -> Decimal | None:
    """What THIS call cost us at the vendor, or ``None`` for "we cannot say".

    🔴 **The missing half of margin (A1).** ``usage_event.provider_cost_usd``
    existed for twelve migrations with no writer, so every margin read "not
    measured". The prices come from ``model_profile`` — the operator's own
    record of what each vendor charges — read at metering time, so a later
    profile edit never rewrites what a past call cost.

    ⚠️ **``None`` means UNKNOWN and is the answer whenever any NEEDED price is
    missing.** A call with cached tokens and no cached price is not costed at
    the input rate — that overstates the cost, understates the margin, and a
    wrong number in the safe direction is still a wrong number that someone
    will renegotiate a contract on. Prices for token kinds this call did not
    consume are not needed and their absence costs nothing.

    ⚠️ **A call with zero tokens everywhere is also ``None``.** Extraction is
    best-effort, and all-zero counts usually mean the provider's shape was not
    recognised — recording $0 for a call we could not read would be a
    measurement nobody made.
    """
    prompt = max(usage.prompt_tokens, 0)
    completion = max(usage.completion_tokens, 0)
    # The extractor records cached reads as a subset of prompt_tokens. Clamp,
    # so a provider that double-reports cannot produce a negative uncached
    # count and with it a negative cost.
    cached = min(max(usage.cached_tokens, 0), prompt)

    if prompt == 0 and completion == 0:
        return None

    uncached = prompt - cached
    total = Decimal(0)
    if uncached > 0:
        if input_per_1m is None:
            return None
        total += Decimal(uncached) * input_per_1m
    if cached > 0:
        if cached_per_1m is None:
            return None
        total += Decimal(cached) * cached_per_1m
    if completion > 0:
        if output_per_1m is None:
            return None
        total += Decimal(completion) * output_per_1m

    return (total / Decimal(1_000_000)).quantize(Decimal("0.00000001"))


def vendor_cost_per_unit_usd(
    quantity: Decimal | None, per_unit_usd: Decimal | None
) -> Decimal | None:
    """What one per-unit call cost us at the vendor, or ``None``.

    The sibling of :func:`vendor_cost_usd` for a task the vendor sells by
    a natural unit rather than by token. ``transcribe`` was the first one
    (D19.2), and ``image`` and ``speak`` joined it on 2026-08-31.

    🔴 **ONE multiply for every per-unit task, and the CALLER picks the
    price** (§6A.10c clause 8). This function never learns which unit it
    holds. ``_record_completion`` reads the task's own unit and hands over
    the matching ``model_profile`` column, so a picture is never costed at a
    per-minute price. *(This was ``vendor_cost_per_minute_usd`` until
    2026-08-31, and the name said what only the caller can know.)*

    ⚠️ **``None`` means UNKNOWN and never zero** — D-AI-7 rule 3. Two things
    produce it. Nobody has priced the model, so ``per_unit_usd`` is
    ``None``. Or nothing measured the call, so ``quantity`` is ``None`` or
    zero. Recording $0.00 for a call we could not read would be a
    measurement nobody made, and it would report a margin of 100 percent.
    """
    if per_unit_usd is None or quantity is None:
        return None
    if quantity <= 0:
        return None
    return (Decimal(quantity) * Decimal(per_unit_usd)).quantize(Decimal("0.00000001"))


#: What the meter asks the provider to answer with on a transcription.
#:
#: 🔴 **The METER owns this field, not the caller** (§6A.10a clause 3).
#: litellm's ``TranscriptionResponse`` declares ``text`` and ``usage`` alone,
#: and it copies a ``duration`` on only when the provider sent one. An
#: OpenAI-family provider sends one only under this format. Without the rule
#: every transcribe call falls to the zero-bill arm, so the meter records
#: zero for all of them. Our own ``acb_stt`` sets the same field before it
#: reads the duration (``packages/acb_stt/acb_stt/litellm_provider.py``).
TRANSCRIPTION_RESPONSE_FORMAT = "verbose_json"


def duration_seconds(response: Any) -> Decimal | None:
    """How many seconds of audio the provider says it heard. Never raises.

    ``None`` means the response carried no duration we recognise. The caller
    bills zero and says so out loud — a completion the customer already holds
    must never fail because the meter could not read it.

    Two shapes, read in this order. litellm gives (measured in 1.86.0, and
    unchanged in 1.103.0)
    ``usage.type == "duration"`` with ``usage.seconds`` on the providers that
    report a usage object. The older shape is a bare ``duration`` attribute
    that litellm copies across from the provider body. Reading the usage
    object FIRST matters, because it is the reported one rather than the
    inferred one.
    """

    def _get(obj: Any, key: str) -> Any:
        if obj is None:
            return None
        if hasattr(obj, "get"):
            try:
                return obj.get(key)
            except Exception:
                return None
        return getattr(obj, key, None)

    def _number(value: Any) -> Decimal | None:
        # A bool is an int in Python, and `True` seconds is not a duration.
        if value is None or isinstance(value, bool):
            return None
        try:
            seconds = Decimal(str(value))
        except Exception:
            return None
        # A negative duration is a broken report, not a credit.
        return seconds if seconds >= 0 else None

    try:
        usage = _get(response, "usage")
        if _get(usage, "type") == "duration":
            reported = _number(_get(usage, "seconds"))
            if reported is not None:
                return reported
        return _number(_get(response, "duration"))
    except Exception:
        return None


def image_count(response: Any) -> Decimal | None:
    """How many pictures the provider RETURNED. Never raises.

    🔴 **The count comes off the RESPONSE, and never off the request's
    ``n``** (§6A.10c clause 5). A provider that answers with fewer pictures
    than the caller asked for must bill fewer. Only the response holds that
    fact.

    ``None`` means the body carried no readable list of images. The caller
    bills zero and says so out loud, because the customer already holds
    whatever came back.

    Two shapes, and both reach us. litellm answers with an ``ImageResponse``
    whose ``data`` is a list of objects. The stub seam in the tests answers
    with a plain dict.

    ⚠️ **THE ``None`` ARM IS STUB-ONLY TODAY, and nobody may read it as a
    live alarm.** ``ImageResponse.__init__``
    (``litellm/types/utils.py:2566`` in litellm 1.103.0, re-measured on
    2026-09-28, and line 2336 in 1.86.0) turns a
    falsy ``data`` into ``[]``, so a real litellm answer reaches this
    function with a list every time and takes the ``Decimal(0)`` arm. The arm
    is KEPT rather than deleted for ONE reason. H-47's native handler seam
    will hand this function a shape litellm never built. Its fence drives a
    dict stub, and it says so.

    📌 **The SECOND reason was false, and review round 2 measured it away.**
    This docstring said a deleted arm would cost the picture call against
    three TOKEN rates. It would not. :func:`vendor_cost_usd` returns ``None``
    when prompt and completion are both zero, as its own docstring states,
    and that is every image call. So the token branch would record
    ``provider_cost_usd`` NULL — the same value the per-unit branch records
    for a quantity of zero. The route coerces a ``None`` count to zero before
    the meter runs, so nothing hands one down either.
    """
    try:
        if isinstance(response, dict):
            data = response.get("data")
        else:
            data = getattr(response, "data", None)
        # A string is a sequence too, and its length is not a picture count.
        if isinstance(data, (str, bytes)) or not isinstance(data, Sequence):
            return None
        return Decimal(len(data))
    except Exception:
        return None


#: What we answer a speech caller with when the provider named no type.
#:
#: *Agent default*, anchored on the vendor: the OpenAI speech endpoint sends
#: MP3 unless the caller asks for another format. A body with no type at all
#: makes a browser guess, and a wrong guess plays nothing.
DEFAULT_SPEECH_MEDIA_TYPE = "audio/mpeg"


def speech_audio(response: Any) -> tuple[bytes, str]:
    """The audio bytes a speech call answered with, and their media type.

    🔴 **The caller reads the provider's own bytes** (§6A.10c clause 2). This
    endpoint answers audio and never JSON, so nothing here re-encodes the
    body or wraps it in a field.

    Three shapes reach us. litellm answers with an
    ``HttpxBinaryResponseContent``, which holds the httpx response and its
    headers. A provider client may answer with bare ``bytes``. The stub seam
    in the tests answers with a plain dict.

    Empty bytes are a legal answer, and this function never raises: a body we
    cannot read reaches the customer as an empty one, which their own player
    reports far better than a 500 does.
    """

    def _media_type(source: Any) -> str | None:
        headers = getattr(getattr(source, "response", None), "headers", None)
        if headers is None:
            return None
        try:
            value = headers.get("content-type")
        except Exception:
            return None
        return value.split(";", 1)[0].strip() if isinstance(value, str) else None

    try:
        if isinstance(response, dict):
            body = response.get("content")
            declared = response.get("media_type")
        elif isinstance(response, (bytes, bytearray)):
            body, declared = response, None
        else:
            body = getattr(response, "content", None)
            declared = _media_type(response)
        if not isinstance(body, (bytes, bytearray)):
            body = b""
        if not isinstance(declared, str) or not declared.strip():
            declared = DEFAULT_SPEECH_MEDIA_TYPE
        return bytes(body), declared
    except Exception:
        return b"", DEFAULT_SPEECH_MEDIA_TYPE


def usage_from_response(response: Any) -> ExtractedUsage:
    """Pull token counters out of a provider response, best-effort.

    Never raises: a provider that reports usage in a shape we do not recognise
    must still return its completion to the customer. An unmetered call is a
    revenue problem; a failed call is a product problem, and the product problem
    is worse. CP-6's gate is where an unmeterable call becomes visible.

    ``cached_tokens`` is normalised across the two reporting styles — Anthropic's
    top-level ``cache_read_input_tokens`` and OpenAI's nested
    ``prompt_tokens_details.cached_tokens`` — because the billing code treats it
    as a subset of ``prompt_tokens`` and must not have to know which provider it
    came from.
    """

    def _get(obj: Any, key: str) -> Any:
        if obj is None:
            return None
        if hasattr(obj, "get"):
            try:
                return obj.get(key)
            except Exception:
                return None
        return getattr(obj, key, None)

    try:
        usage = _get(response, "usage")
        if usage is None:
            return ExtractedUsage()

        prompt = _get(usage, "prompt_tokens") or 0
        completion = _get(usage, "completion_tokens") or 0

        # ⚠️ WHICH field answered is the convention signal, so record it here
        # and nowhere else — this is the only place that knows.
        convention: str | None = None
        cached = _get(usage, "cache_read_input_tokens")
        if isinstance(cached, int):
            convention = "sibling"
        else:
            details = _get(usage, "prompt_tokens_details")
            cached = _get(details, "cached_tokens")
            if isinstance(cached, int):
                convention = "subset"
        if not isinstance(cached, int):
            cached = 0
            convention = None

        return ExtractedUsage(
            prompt_tokens=int(prompt) if isinstance(prompt, int) else 0,
            completion_tokens=int(completion) if isinstance(completion, int) else 0,
            cached_tokens=cached,
            cache_convention=convention,
            vendor_reported_cost_usd=vendor_reported_cost_usd(response),
        )
    except Exception:
        return ExtractedUsage()


#: Where litellm leaves a provider-reported cost. OpenRouter returns
#: ``usage.cost`` and litellm's OpenRouter transform copies it here.
#:
#: ⚠️ **Read as ONE string in ONE place.** It is litellm's internal shape, not
#: a public contract, so a second copy of this key somewhere else is a second
#: thing to find the day litellm renames it.
#:
#: 🔴 **Fenced against the INSTALLED litellm** by
#: ``test_router_reported_cost.py::test_litellms_own_openrouter_transform_writes_the_key_we_read``,
#: which runs litellm's real OpenRouter transform (re-measured in 1.103.0).
#:
#: ⚠️ **A STREAMED call does not reach this key.** litellm writes it on the
#: buffered response. On a stream, the final chunk carries ``usage.cost``
#: instead, and litellm 1.103.0 copies it onto its own assembled response
#: only (``CustomStreamWrapper._propagate_usage_cost_to_hidden_params``),
#: which ``relay_stream`` never sees. So a streamed OpenRouter call records
#: the computed cost, as it did on 1.86.0.
_LITELLM_COST_KEY = "llm_provider-x-litellm-response-cost"


def vendor_reported_cost_usd(response: Any) -> Decimal | None:
    """What the vendor said this call cost, or ``None`` when it said nothing.

    🔴 **A MEASUREMENT, not our arithmetic.** OpenRouter reports ``usage.cost``
    — the amount it actually billed us — and litellm's OpenRouter transform
    lifts it into ``_hidden_params``. litellm asks for it on every OpenRouter
    call by itself, so nothing in the request has to opt in.

    ⚠️ **Silence is ``None``, never zero.** Most vendors report no cost at all,
    and a zero would say "this call was free" to every margin query that reads
    it. D-AI-7 rule 3: unknown is never zero.

    ⚠️ **A reported zero IS kept.** A free-tier model legitimately costs
    nothing, and that is a measurement we should record as one. Only an absent
    or unreadable value becomes ``None``.

    ⚠️ **Never raises.** Metering is best-effort and must not fail a completion
    the customer already holds — the same posture the rest of this module takes.
    """
    try:
        hidden = getattr(response, "_hidden_params", None)
        if not isinstance(hidden, dict):
            return None
        headers = hidden.get("additional_headers")
        if not isinstance(headers, dict):
            return None
        return reported_cost_usd(headers.get(_LITELLM_COST_KEY))
    except (InvalidOperation, ValueError, TypeError, AttributeError):
        return None


def reported_cost_usd(raw: Any) -> Decimal | None:
    """One vendor-stated USD figure → a Decimal at 8 places, or ``None``.

    🔴 **The ONE parse of a vendor-reported cost.** The litellm path above
    and the native handlers (``handlers.py``, CP-13h) both read a vendor's
    own figure through here, so the rules below have one home.

    A number or a numeric string reads. A bool, a negative, NaN, infinity or
    anything else is ``None``. ⚠️ **Never raises**, because a missing cost must
    never fail a call the customer already holds.
    """
    try:
        if raw is None or isinstance(raw, bool):
            return None
        if not isinstance(raw, (int, float, str, Decimal)):
            return None
        # Through `str`, so a float's binary error never enters money maths.
        cost = Decimal(str(raw).strip())
        # A negative charge is not a thing a vendor does. Reading one means we
        # misunderstood the field, and a wrong number is worse than no number.
        # ⚠️ NaN raises on this comparison, and infinity on the quantize.
        if cost < 0:
            return None
        # 🔴 A CEILING (CP-13h review). `usage_event.provider_cost_usd` is
        # NUMERIC(14, 8), so a huge figure fails the INSERT and the usage row
        # is lost. No single call costs this much. Above it the figure is
        # misread, so the meter falls back to its computed cost.
        if cost > MAX_REPORTED_COST_USD:
            _log.warning(
                "router.reported_cost_above_ceiling",
                extra={"reported_cost_usd": str(cost)},
            )
            return None
        return cost.quantize(Decimal("0.00000001"))
    except (InvalidOperation, ValueError, TypeError, AttributeError):
        return None


#: The largest vendor-stated cost of ONE call that the meter believes, in USD.
MAX_REPORTED_COST_USD = Decimal("1000")


# ── Streaming relay (CP-4b) ─────────────────────────────────────────────────

#: The sentinel every OpenAI-compatible client waits for. A client that never
#: sees it holds the connection open until its own timeout.
SSE_DONE = b"data: [DONE]\n\n"

_DATA_PREFIX = b"data:"


def frame_of(chunk: Any) -> bytes:
    """Serialise ONE provider chunk into ONE SSE frame.

    ⚠️ **This is the only place the Router serialises anything on the streaming
    path**, and it runs only for a source that yields OBJECTS. A source that
    already yields frames reaches the client untouched — see ``relay_stream``.

    ⚠️ **Byte-identity is guaranteed from here outward, not from the provider's
    socket.** litellm parses the provider's SSE and re-emits objects, so the
    original bytes are gone before the Router sees them. CP-4b's done-when 1 is
    fenced through the ``set_provider_call`` seam for exactly this reason: the
    seam is the boundary we control, and the Router must not alter what crosses
    it.
    """
    if isinstance(chunk, (bytes, bytearray)):
        return bytes(chunk)
    dump = getattr(chunk, "model_dump_json", None)
    body = dump(exclude_none=True) if callable(dump) else json.dumps(chunk, default=str)
    return b"data: " + body.encode("utf-8") + b"\n\n"


def usage_from_frame(frame: bytes) -> ExtractedUsage:
    """Pull usage out of an already-encoded SSE frame. Never raises.

    A raw-frame source still has to be meterable, or the seam that makes CP-4b
    testable without a provider account could not exercise the metering clauses.
    """
    try:
        line = frame.strip()
        if not line.startswith(_DATA_PREFIX):
            return ExtractedUsage()
        body = line[len(_DATA_PREFIX) :].strip()
        if body == b"[DONE]" or not body:
            return ExtractedUsage()
        return usage_from_response(json.loads(body))
    except Exception:
        return ExtractedUsage()


def _is_done(frame: bytes) -> bool:
    return frame.strip() == b"data: [DONE]"


@dataclass(frozen=True)
class ReadChunk:
    """One provider chunk as the relay reads it: the frame, the counts, the end."""

    frame: bytes
    usage: ExtractedUsage
    #: The provider's own ``[DONE]``. After it no usage can come.
    done: bool


def read_chunk(chunk: Any) -> ReadChunk:
    """Read ONE provider chunk. The one reader of the relay and of the head."""
    raw = isinstance(chunk, (bytes, bytearray))
    frame = bytes(chunk) if raw else frame_of(chunk)
    return ReadChunk(
        frame=frame,
        usage=usage_from_frame(frame) if raw else usage_from_response(chunk),
        done=_is_done(frame),
    )


def _this_task_is_cancelled() -> bool:
    """True when somebody cancelled the task that runs now.

    A ``CancelledError`` out of the provider stream has two sources. The server
    cancels the response task when the caller leaves. A provider library can
    also leak one of its own, and then nobody asked this task to stop.
    """
    task = asyncio.current_task()
    return task is not None and task.cancelling() > 0


async def relay_stream(
    source: Any,
    *,
    on_finish: Callable[[ExtractedUsage, bool, bool], None],
) -> AsyncIterator[bytes]:
    """Relay provider frames to the client unaltered, then meter exactly once.

    ``on_finish(usage, started, client_left)`` runs **exactly once**, in a
    ``finally``, so it runs on a clean end, on a provider error mid-stream, and
    on a client that disconnects. ``started`` is False when no frame was ever
    produced.

    🔴 **``client_left`` says WHY the relay ended** (task 3638). It is True only
    when the caller stopped it while the provider still had frames to send:

    * ``GeneratorExit`` at the ``yield``. The caller left between two frames.
    * ``CancelledError`` in the wait for the next provider frame. The server
      cancels the response task when the caller leaves in that wait.

    It is False for a clean end and for a provider error. It is also False when
    the provider had already ended, because a client may stop reading at
    ``[DONE]``. A provider that ended with no usage is a broken answer, whoever
    left after it.

    The four CP-4b hazards, each answered here:

    * **Byte-identity** — a frame that arrives as ``bytes`` is yielded as it
      arrived. Nothing re-encodes it.
    * **Exactly one usage row** — one ``finally``, one call, whatever the exit.
    * **The abandoned stream** — the client's disconnect ends this generator at
      the ``yield`` or in the wait. ``finally`` still runs, so the stream still
      writes its one row. With no usage frame yet, that row bills zero
      (`credit_pricing.md` §3.2a).
    * **The phantom row** — a call that fails before its first frame leaves
      ``started`` False, and the caller writes nothing. That defect is what
      produced the 501 this replaces.

    ⚠️ ``on_finish`` is SYNCHRONOUS on purpose. Awaiting inside a generator that
    is being closed is not reliable, and the write is a single insert. It blocks
    the loop for that insert, which is the cheaper of the two failures.
    """
    started = False
    seen_done = False
    # The provider sent its sentinel, or its stream ran out.
    provider_ended = False
    client_left = False
    usage = ExtractedUsage()
    try:
        async for chunk in source:
            read = read_chunk(chunk)
            # LAST report wins. A provider that sends `stream_options.
            # include_usage` puts the real counts in the final frame, and the
            # frames before it carry none.
            if read.usage.prompt_tokens or read.usage.completion_tokens:
                usage = read.usage
            if read.done:
                seen_done = provider_ended = True
            started = True
            yield read.frame
        provider_ended = True
        if not seen_done:
            # The source ended without the sentinel. Send it, or every
            # OpenAI-compatible client waits for a frame that never comes.
            yield SSE_DONE
    except GeneratorExit:
        client_left = not provider_ended
        raise
    except asyncio.CancelledError:
        client_left = not provider_ended and _this_task_is_cancelled()
        raise
    finally:
        on_finish(usage, started, client_left)


# ── Failover: which upstream errors are worth trying the next step for ──────


#: An unbounded chain is an unbounded bill and an unbounded wait. litellm is
#: already told `num_retries: 1`, so three steps is up to six provider calls
#: on one request — which is the ceiling, not the target.
MAX_CHAIN_ATTEMPTS = 3

#: Statuses where the REQUEST is wrong. Every step fails these identically, so
#: walking the chain spends money to learn nothing.
#:
#: ⚠️ **413 is deliberately here.** A model with a bigger window might accept an
#: over-long payload, so retrying is tempting — and each attempt re-uploads the
#: whole thing. Paying three times to maybe fit is the wrong default.
TERMINAL_STATUSES = frozenset({400, 404, 413, 422})

#: Statuses that say OUR ACCOUNT at this vendor cannot serve. A second model
#: from the SAME vendor uses the same key and the same balance, so it fails the
#: same way — skip that vendor entirely and try the next one in the chain.
#:
#: 🔴 **402 joined on 2026-09-29 (owner decision).** An empty account answers
#: 402 to every call. It was not retryable, so one empty vendor stopped every
#: tier bound to it, even a tier with a backup on another vendor. From
#: 2026-09-26 to 09-28 an empty DeepSeek account stopped all AI on the box.
CREDENTIAL_STATUSES = frozenset({401, 402, 403})


#: The phrases that mark a vendor refusal as a BILLING refusal. A closed list
#: of specific vendor sentences, matched in lower case against the message.
#:
#: 🔴 **Why this exists (2026-11-17).** The Anthropic account ran dry and
#: Anthropic answered HTTP 400, not 402. A 400 is terminal, so the walk never
#: reached the DeepSeek steps behind it, for over two hours.
#: ⚠️ A bare word such as ``billing`` is left out on purpose. A vendor 400 can
#: quote the request back, and a customer can write that word. Only a whole
#: vendor phrase may mark a refusal as billing.
BILLING_PHRASES: dict[str, tuple[str, ...]] = {
    "anthropic": (
        "credit balance is too low",  # HTTP 400, an empty balance
        "you have reached your specified api usage limits",  # HTTP 400, our own cap
    ),
    # ⚠️ Not ``insufficient_quota``: litellm drops the error code from str(exc)
    # for ``openai/``, so only the sentence survives. Gemini sends the SAME
    # sentence on a per-minute 429, so the phrase must stay OpenAI-only.
    "openai": ("exceeded your current quota",),
    "deepseek": ("insufficient balance",),
    "openrouter": ("insufficient credits", "requires more credits"),
}

#: Statuses that a billing phrase may lift to 402. Other statuses keep their own.
_BILLING_LIFTED = frozenset({400, 403, 429})


def effective_status(exc: BaseException, vendor: str | None = None) -> int | None:
    """The status that the failover policy reads for a vendor error.

    402 when the error is a billing refusal, else the error's own status. A
    billing refusal is a 400, 403 or 429 whose message holds a
    :data:`BILLING_PHRASES` entry for THIS vendor. An unknown vendor never lifts.

    🔴 **The message is read to MATCH it and is never kept.** Nothing here
    logs, stores or returns it (the rule of :func:`describe_failure`). Only
    the status leaves.
    """
    status = getattr(exc, "status_code", None)
    phrases = BILLING_PHRASES.get(vendor or "")
    if status not in _BILLING_LIFTED or not phrases:
        return status
    try:
        text = str(exc).lower()
    except Exception:  # an odd error must not break the walk
        return status
    return 402 if any(p in text for p in phrases) else status


def is_retryable(status: int | None) -> bool:
    """Is another step worth trying?

    ⚠️ **`None` is retryable, and that is the common case.** A timeout, a DNS
    failure and a dropped connection all arrive with no status. Those are
    exactly the provider-down shapes a chain exists for, so treating "no
    status" as terminal would make failover fire only for the errors that
    least need it.
    """
    if status is None:
        return True
    if status in TERMINAL_STATUSES:
        return False
    if status in CREDENTIAL_STATUSES:
        return True
    return status == 408 or status == 429 or status >= 500


class UpstreamFailed(Exception):
    """Every step of the chain refused, or one refused terminally.

    ⚠️ **Carries a STATUS, not a message.** The upstream message can quote the
    request, and the request can carry customer content — so the caller maps
    the status to its own wording and the provider's text never leaves here.
    """

    def __init__(self, status: int | None, *, vendor: str | None = None) -> None:
        super().__init__(f"upstream failed with {status}")
        self.status = status
        #: The vendor of the step that refused last, such as ``deepseek``. A
        #: catalog name, never request text. ``None`` when no step ran.
        self.vendor = vendor


#: The request parameters that a refusal line may NAME. A closed set of OUR
#: words, so the line can say which parameter a vendor objected to and still
#: hold no text of the vendor's message.
#:
#: 🔴 **Why this exists (2026-10-09).** Every System-1 request got a 400 for
#: days. The line said ``router.provider_error`` and nothing else, so the
#: cause was a guess. ``response_format`` in the line would have named it.
#: ⚠️ Common English words (``user``, ``stop``, ``tools``) are left out on
#: purpose. They would match ordinary prose that a vendor quotes back.
ERROR_HINTS: tuple[str, ...] = (
    "response_format",
    "json_schema",
    "json_object",
    "tool_choice",
    "parallel_tool_calls",
    "reasoning_effort",
    "max_tokens",
    "max_completion_tokens",
    "logit_bias",
    "presence_penalty",
    "frequency_penalty",
    "top_p",
    "stream_options",
    "context_length",
)

_ERROR_CLASS = re.compile(r"[A-Za-z_][A-Za-z0-9_]{0,63}")


def describe_failure(failed: UpstreamFailed) -> dict[str, Any]:
    """The fields of a refusal log line. A status, a class and OUR words only.

    * ``upstream_status``: what the vendor answered.
    * ``vendor``: the catalog name of the step that refused.
    * ``error_class``: the type name of the vendor's error, such as
      ``BadRequestError``. A type name is code, never content.
    * ``hints``: each :data:`ERROR_HINTS` word that the vendor's message
      names. The message itself never leaves this function.
    """
    cause = failed.__cause__
    name = type(cause).__name__ if cause is not None else "none"
    error_class = name if _ERROR_CLASS.fullmatch(name) else "unnamed"
    hints: list[str] = []
    if cause is not None:
        try:
            text = str(cause).lower()
        except Exception:  # an odd error must not break the log line
            text = ""
        hints = [w for w in ERROR_HINTS if re.search(rf"\b{w}\b", text)]
    # OUR word, set by the classification and never by a match on the message.
    if failed.status == 402:
        hints.insert(0, "billing")
    return {
        "upstream_status": failed.status,
        "vendor": failed.vendor or "none",
        "error_class": error_class,
        "hints": ",".join(hints) or "none",
    }


def find_schema_too_large(exc: BaseException | None) -> BaseException | None:
    """The ``SchemaTooLarge`` inside *exc*, or None. It declares itself with
    ``schema_too_large = True``, so the router imports nothing from the count
    (``test_only_main_calls_the_count`` keeps that).

    litellm wraps the original error for some vendors (Bedrock answers
    ``APIConnectionError`` 500), so this walks ``__cause__`` and
    ``__context__``. A visited set guards against a cycle. Read in
    :func:`walk_chain` and in no other function, like ``terminal``.
    """
    seen: set[int] = set()
    pending: list[BaseException | None] = [exc]
    while pending:
        current = pending.pop()
        if current is None or id(current) in seen:
            continue
        seen.add(id(current))
        if getattr(current, "schema_too_large", False) is True:
            return current
        pending.append(current.__cause__)
        pending.append(current.__context__)
    return None


async def walk_chain(
    attempts: Sequence[ResolvedTier],
    attempt: Callable[[ResolvedTier], Awaitable[Any]],
    on_failover: Callable[[ResolvedTier, ResolvedTier, int | None], None] | None = None,
    on_refusal: Callable[[ResolvedTier, int | None], None] | None = None,
    on_success: Callable[[ResolvedTier], None] | None = None,
) -> tuple[Any, ResolvedTier]:
    """Try each step in order and return the first answer, and who gave it.

    🔴 **The ONE failover policy in the product.** Both serving shapes walk
    through here — the buffered call (:func:`call_chain`) and the stream
    (:func:`open_stream_chain`). `TERMINAL_STATUSES`, `CREDENTIAL_STATUSES` and
    `is_retryable` are read in this function and in no other, so a stream can
    never grow a second opinion about what a vendor 500 means.

    ⚠️ **Returns the step that ANSWERED, and the caller must bill from it.** An
    Opus request that fell over to Haiku costs Haiku. Pricing the intended step
    would overcharge a customer for a model they did not get.

    ⚠️ **A vendor that answers 401 is struck off for the rest of the walk.**
    Every model from that vendor presents the same key of ours, so trying a
    second one spends a round trip to learn what we already know.

    `attempt` is a callable because the two shapes differ in what "an answer"
    is: a response body for one, an open stream plus its first chunk for the
    other. The POLICY does not differ, so it is written once.

    🔴 **`on_refusal` sees EVERY failed step, and a failover hides one.**
    Measured 2026-09-28: DeepSeek answered 402 for two days. A chain that
    fell over to a second vendor served the customer and said nothing, so the
    empty account left no trace but a log line. The hook is how
    ``provider_balance`` counts refusals per vendor. It runs inside a
    ``suppress``, so a broken hook can never change what the walk does.

    ⚠️ **`on_success` sees the step that ANSWERED.** A single 403 or 429 is
    often one moderated prompt or one busy minute. An answer from the same
    vendor after it proves the account still serves, and clears the alarm.
    """
    dead_vendors: set[str] = set()
    for position, step in enumerate(attempts):
        vendor = step.model.split("/", 1)[0]
        if vendor in dead_vendors:
            continue
        try:
            answer = await attempt(step)
        except Exception as exc:
            # 🔴 **A schema past the cap is the CUSTOMER's request, on every
            # vendor** (AROH 4946). No other vendor can take it, and no vendor
            # is at fault. So no refusal, no strike and no failover: the walk
            # ends at once with a 400. The cause is the SchemaTooLarge itself,
            # whose text is our rule and quotes nothing from the request.
            too_large = find_schema_too_large(exc)
            if too_large is not None:
                raise UpstreamFailed(400, vendor=vendor) from too_large
            # ⚠️ The effective status, so a billing 400 reads as the 402 it is.
            status = effective_status(exc, vendor)
            if on_refusal is not None:
                # Best effort. Recording a refusal must never become a second
                # failure on a call that is already failing.
                with contextlib.suppress(Exception):
                    on_refusal(step, status)
            # 🔴 **An error may declare that its whole VENDOR cannot serve
            # the request** (AROH-4, ``VertexRefused``). The walk strikes
            # the vendor and goes on, whatever the status says. Read here
            # and in no other function, like ``terminal``.
            skip_vendor = getattr(exc, "skip_vendor", False) is True
            if status in CREDENTIAL_STATUSES or skip_vendor:
                dead_vendors.add(vendor)
            remaining = [
                s for s in attempts[position + 1 :] if s.model.split("/", 1)[0] not in dead_vendors
            ]
            # 🔴 **An error may declare itself TERMINAL** (§6A.14 CP-13a). A
            # native vendor that answered 200 with a body we cannot read has
            # already been PAID. A second step would pay a second vendor for
            # the same request, so the walk stops here. The flag is read in
            # this function and in no other, like every other failover rule.
            if (
                (not is_retryable(status) and not skip_vendor)
                or not remaining
                or getattr(exc, "terminal", False) is True
            ):
                raise UpstreamFailed(status, vendor=vendor) from exc
            if on_failover is not None:
                on_failover(step, remaining[0], status)
        else:
            if on_success is not None:
                # Same discipline as `on_refusal`: a broken hook never
                # costs the customer the answer we already hold.
                with contextlib.suppress(Exception):
                    on_success(step)
            return answer, step
    # Unreachable while `attempts` is non-empty: the loop either returns or
    # raises. Kept so a future edit that empties it fails loudly.
    raise UpstreamFailed(None)


async def call_chain(
    attempts: Sequence[ResolvedTier],
    kwargs_for: Callable[[ResolvedTier], dict[str, Any]],
    on_failover: Callable[[ResolvedTier, ResolvedTier, int | None], None] | None = None,
    on_refusal: Callable[[ResolvedTier, int | None], None] | None = None,
    on_success: Callable[[ResolvedTier], None] | None = None,
) -> tuple[Any, ResolvedTier]:
    """Walk the chain for a BUFFERED completion.

    🔴 **This is D-AI-5 actually doing something.** Until it existed the chain
    was configuration the Router stored and never read.

    Lives here, not in the route, because a route needs FastAPI and a test of
    failover ORDER should not. `kwargs_for` is a callable for the same reason:
    building a provider call needs the request, the credential and the clamp,
    and none of that is this function's business.
    """

    async def _attempt(step: ResolvedTier) -> Any:
        return await call_provider(**kwargs_for(step))

    return await walk_chain(attempts, _attempt, on_failover, on_refusal, on_success)


async def aclose_quietly(source: Any) -> None:
    """Close one provider stream, and never raise while doing it.

    🔴 **The ONE close in the streaming path.** The walk closes a LOSER here,
    and the route closes the WINNER through the same function. Two spellings
    of "let go of a socket" is how one of them ends up forgotten.

    ⚠️ **Degrades when ``aclose`` is absent.** A source is whatever the
    provider SDK handed back. litellm's ``CustomStreamWrapper`` has one, and a
    plain async generator has one, but a future SDK shape may not — and a
    missing cleanup hook must not become an AttributeError on the serving
    path.

    ⚠️ **Safe on a stream that is already finished.** ``CustomStreamWrapper.
    aclose`` clears its inner stream and no-ops the second time, and an
    exhausted async generator returns at once. So the caller may close on
    every exit rather than reasoning about which exit it took.
    """
    aclose = getattr(source, "aclose", None)
    if aclose is None:
        return
    with contextlib.suppress(Exception):
        await aclose()


async def open_stream_chain(
    attempts: Sequence[ResolvedTier],
    kwargs_for: Callable[[ResolvedTier], dict[str, Any]],
    on_failover: Callable[[ResolvedTier, ResolvedTier, int | None], None] | None = None,
    on_refusal: Callable[[ResolvedTier, int | None], None] | None = None,
    on_success: Callable[[ResolvedTier], None] | None = None,
) -> tuple[list[Any], Any, ResolvedTier]:
    """Open a provider STREAM, pull its first chunk, and walk while doing it.

    Returns ``(head, source, step)``. ``head`` holds the first chunk, or
    nothing at all. ``source`` is the rest of the stream, already open.

    🔴 **Pulling the first chunk HERE is what makes a stream fail over.** An
    attempt that only opened the stream would call the next step for a refused
    connection and not for a provider that accepts the socket and then dies —
    which is the common outage shape. The first chunk is the earliest proof
    that a step will answer.

    ⚠️ **The caller must replay ``head``, exactly once.** It has left the
    provider and no second attempt can produce it again. The client is owed it
    and is owed it one time.

    ⚠️ **A stream that opens and yields NOTHING is an ANSWER, not a failure.**
    ``StopAsyncIteration`` returns an empty ``head`` rather than walking on. A
    provider that completed with no content has served the request, and paying
    a second vendor to repeat it would bill twice for one empty answer.
    """

    async def _attempt(step: ResolvedTier) -> tuple[list[Any], Any]:
        source = await call_provider(**kwargs_for(step))
        iterator = aiter(source)
        try:
            return [await anext(iterator)], iterator
        except StopAsyncIteration:
            return [], iterator
        except BaseException:
            # The socket is ours the moment the open succeeds. A step we walk
            # away from must not leave a provider connection behind it.
            await aclose_quietly(iterator)
            raise

    (head, source), step = await walk_chain(
        attempts, _attempt, on_failover, on_refusal, on_success
    )
    return head, source, step
