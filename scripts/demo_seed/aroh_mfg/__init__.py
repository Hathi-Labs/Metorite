"""Aroh manufacturing demo seed: Kaveri Precision Industries (task 6276).

Run it from the repo root:

    uv run python -m scripts.demo_seed.aroh_mfg.run [--local] [--only <mod>] [--reset-only]

``world`` holds the fictional data, ``ctx`` the run context, ``guard`` the
fail-closed checks and ``run`` the entry point. Each slice module (people,
work, email, crm, knowledge, approvals, chat, team_chats, whatsapp, artifacts)
exposes ``seed(ctx)``, ``reset(ctx)`` and ``verify(ctx) -> dict[str, int]``.
"""
