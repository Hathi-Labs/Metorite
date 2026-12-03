"""Org glossary — the user's jargon, biased into transcription.

Terms (product names, people, customers, acronyms) are injected into the STT
prompt so the engine spells them right — fixing the most common transcript
errors before they propagate into notes/actions/search (spec §4 Tier-1 item 6).
The pipeline calls ``glossary_prompt(owner_email)`` at transcription time.

⚠️ The list is PER MEMBER in one organization: a row is keyed by
``(organization_id, user_id, lower(term))``. No list of the whole org exists.

ONE READER (MEM-10, ``memory_architecture.md`` §11.2). :func:`read_glossary_terms`
is the one query of the terms. Three callers use it: the route
``GET /notes/glossary``, the transcription reader :func:`glossary_prompt`, and
the chat (``orchestrator.chat_glossary``, behind ``CHAT_GLOSSARY_ORGS``, whose
one reader is :func:`chat_glossary_allowed`).
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user
from acb_common import get_settings
from acb_common.db import current_tenant
from fastapi import Depends, HTTPException
from gateway.routes.notes.core import _log, _tenant_session, router
from pydantic import BaseModel
from sqlalchemy import text

# Keep the injected prompt bounded — whisper's prompt window is small and a
# huge term list dilutes the bias. Cap terms and total chars.
_MAX_TERMS = 200
_MAX_PROMPT_CHARS = 900


class GlossaryTerm(BaseModel):
    id: str
    term: str


class AddTermRequest(BaseModel):
    term: str


def chat_glossary_allowed(organization_id: str | None) -> bool:
    """True when ``CHAT_GLOSSARY_ORGS`` holds the org, or holds ``*``. Default OFF.

    MEM-10 (``memory_architecture.md`` §11.2). THE reader of the chat switch.
    On, the chat shows the member's own glossary terms of the run's org in its
    per-turn context (``orchestrator.chat_glossary``). The org is the run's
    bound tenant, never request input (R5). It reads ``get_settings()`` on
    each call, so a flag reload applies a change with no restart. No org is
    False.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    raw = str(getattr(get_settings(), "chat_glossary_orgs", "") or "")
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed


async def read_glossary_terms(db: Any, user_id: str, organization_id: str | None) -> list[Any]:
    """THE reader of the glossary: the rows ``(id, term)`` of ONE member in ONE org.

    The rows sort by ``lower(term)``. *db* is a session of the tenant
    *organization_id*. The SQL names the org too, so a role that bypasses RLS
    still reads one org only. No member or no org gives ``[]`` (fail closed).
    Callers: :func:`list_glossary`, :func:`glossary_prompt` and
    ``orchestrator.chat_glossary.terms_for_member`` (MEM-10). Fences:
    ``tests/unit/test_chat_glossary_block.py`` and
    ``tests/unit/test_memory_isolation_r8.py``.
    """
    if not user_id or not organization_id:
        return []
    return list(
        (
            await db.execute(
                text(
                    "SELECT id, term FROM notes_glossary WHERE user_id = :u "
                    "AND organization_id = CAST(:o AS uuid) ORDER BY lower(term)"
                ),
                {"u": user_id, "o": str(organization_id)},
            )
        ).fetchall()
    )


@router.get("/glossary")
async def list_glossary(
    user: UserContext = Depends(get_current_user),
) -> list[GlossaryTerm]:
    async with _tenant_session() as db:
        rows = await read_glossary_terms(db, user.email or "anonymous", current_tenant())
    return [GlossaryTerm(id=str(r.id), term=r.term) for r in rows]


@router.post("/glossary", status_code=201)
async def add_term(
    body: AddTermRequest,
    user: UserContext = Depends(get_current_user),
) -> GlossaryTerm:
    term = body.term.strip()
    if not term:
        raise HTTPException(status_code=400, detail="empty term")
    if len(term) > 120:
        raise HTTPException(status_code=400, detail="term too long")
    async with _tenant_session() as db:
        # Idempotent per (org, user, case-folded term): return the existing row.
        # The target is the per-org index of task 3844 (migration *_notes_keys_per_org).
        row = (
            await db.execute(
                text(
                    "INSERT INTO notes_glossary (user_id, term) VALUES (:u, :t) "
                    "ON CONFLICT (organization_id, user_id, lower(term)) "
                    "DO UPDATE SET term=EXCLUDED.term "
                    "RETURNING id, term"
                ),
                {"u": user.email or "anonymous", "t": term},
            )
        ).fetchone()
    _log.info("notes.glossary_add", user=user.email, term=term)
    return GlossaryTerm(id=str(row.id), term=row.term)


@router.delete("/glossary/{term_id}", status_code=204)
async def delete_term(
    term_id: str,
    user: UserContext = Depends(get_current_user),
) -> None:
    async with _tenant_session() as db:
        await db.execute(
            text("DELETE FROM notes_glossary WHERE id=:id AND user_id=:u"),
            {"id": term_id, "u": user.email or "anonymous"},
        )


def format_glossary_prompt(terms: list[str]) -> str:
    """Build the STT bias prompt from a term list (bounded). Empty → ''.

    Phrased as a hint sentence so whisper treats the terms as vocabulary context
    rather than transcribable content."""
    clean = [t.strip() for t in terms if t and t.strip()][:_MAX_TERMS]
    if not clean:
        return ""
    joined = ", ".join(clean)
    if len(joined) > _MAX_PROMPT_CHARS:
        joined = joined[:_MAX_PROMPT_CHARS].rsplit(",", 1)[0]
    return f"Glossary of terms that may be used: {joined}."


async def glossary_prompt(user_id: str, organization_id: str | None = None) -> str:
    """Load a user's glossary in ONE organization and format it for the STT
    prompt. Best-effort: returns '' if unavailable, so transcription never
    blocks on it.

    Task 4276 (R5). The read runs in ``tenant_session(org)``. ``org`` is
    *organization_id*, else the tenant bound to this context. A member request
    binds it, and ``asyncio.create_task`` copies that binding into the spawned
    ``pipeline.run_transcription``. With no organization, the answer is '':
    an address can be a member of several orgs, so the address alone never
    picks the terms (fail closed). The SQL names the organization too, so a
    role that bypasses RLS still reads one org only. ``meeting`` has no
    ``organization_id`` column, so the meeting row cannot give it.
    Fence: ``tests/unit/test_memory_isolation_r8.py::
    test_glossary_org_b_reads_no_term_of_org_a``.
    """
    if not user_id:
        return ""
    org = organization_id or current_tenant()
    if not org:
        return ""
    try:
        async with _tenant_session(str(org)) as db:
            rows = await read_glossary_terms(db, user_id, str(org))
        return format_glossary_prompt([r.term for r in rows])
    except Exception as exc:
        _log.warning("notes.glossary_prompt_failed", error=str(exc)[:200])
        return ""
