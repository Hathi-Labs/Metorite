"""Projects · file import — upload an export, see the dry run, confirm the mapping.

Spec: ``project-docs/specs/project_import.md`` §7.1 to §7.6 · decision **D80**
(amends D52.2) · board **WS-41** slice I-2.

    POST /projects/import/runs                   upload files → a run with its plan
    GET  /projects/import/runs                   this organization's runs
    GET  /projects/import/runs/{run_id}          one run
    PUT  /projects/import/runs/{run_id}/mapping  save the choices → a new plan
    POST /projects/import/runs/{run_id}/apply    start, or resume, the writer

The parse and the plan are the pure modules under ``importer/``. The writer is
``import_writer.py`` (I-3). This module does the HTTP, the disk, the reads the
plan needs, and the one transition into ``applying``.

Three gates, in this order, on every route:

1. **The flag** ``PROJECTS_IMPORT``, default OFF (§7.5). Off, every route
   answers 404, so a dark feature says nothing about itself.
2. **The permission** ``admin:access:manage``, the one the CRM's Zoho import
   uses (§7.4, §11 Q-2). An import creates a whole space with an org grant,
   which is an admin's act. ⚠️ This is the FIRST Projects route that calls
   ``require_permission`` (H-121 records that the others gate on visibility
   alone).
3. **The tenant** comes from the caller's session through
   ``require_organization`` and the request-bound ``tenant_session``. Never
   from the upload or the body (R5 (e)).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import shutil
import uuid
from pathlib import Path
from typing import Annotated, Any

from acb_auth import UserContext, get_current_user, require_permission
from acb_common.brand import product_name
from fastapi import Depends, File, Form, HTTPException, UploadFile
from gateway.db import acting_through
from gateway.routes.projects import import_discard
from gateway.routes.projects.core import (
    _TRUTHY,
    _log,
    _tenant_session,
    actor,
    load_visible_project,
    require_organization,
    resolve_visibility,
    router,
    transient_as_409,
)
from gateway.routes.projects.importer import clickup
from gateway.routes.projects.importer.bundle import ImportBundle
from gateway.routes.projects.importer.plan import (
    ImportMapping,
    build_plan,
    choose,
    usable_choices,
)
from gateway.routes.projects.importer.text import decode, read_csv
from sqlalchemy import text

#: §7.5 — ship dark. Read at call time, like ``PROJECTS_ORG_VOCABULARIES``.
IMPORT_FLAG = "PROJECTS_IMPORT"
#: §7.4 — an admin's act.
IMPORT_PERMISSION = "admin:access:manage"
#: §7.2 — where uploads wait until the run ends.
IMPORT_DIR_ENV = "PROJECT_IMPORT_DIR"
DEFAULT_IMPORT_DIR = "data/project_imports"

#: §7.4 limits.
MAX_FILE_BYTES = 50 * 1024 * 1024
MAX_FILES = 5
MAX_TASKS = 20_000

#: A run the admin may still change. ``applying`` and later belong to I-3.
EDITABLE_STATES = frozenset({"uploaded", "planned"})

#: Source slug → adapter. One entry per tool; §9 adds the rest, one per slice.
ADAPTERS = {clickup.SOURCE: clickup}

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._ -]+")

# ── the SQL ─────────────────────────────────────────────────────────────────
#
# Module constants, so ``tests/live/live_ws41_import.py`` runs these exact
# statements against a real Postgres (R8). Every statement names the tenant
# explicitly as well as through RLS: the policy is the second lock, not the
# only one.

INSERT_RUN_SQL = (
    "INSERT INTO pm_import_runs "
    "  (id, organization_id, created_by, source, state, files, mapping, plan) "
    "VALUES (CAST(:id AS uuid), CAST(:org AS uuid), :who, :source, 'planned', "
    "        CAST(:files AS jsonb), CAST(:mapping AS jsonb), CAST(:plan AS jsonb)) "
    "RETURNING *"
)
LIST_RUNS_SQL = (
    "SELECT id, source, state, created_by, created_at, updated_at, finished_at, "
    "       plan->'summary' AS summary, report "
    "  FROM pm_import_runs "
    " WHERE organization_id = CAST(:org AS uuid) "
    " ORDER BY created_at DESC LIMIT 50"
)
#: Discard an OPEN run (I-6): it wrote nothing, so nothing is undone.
DISCARD_OPEN_SQL = (
    "UPDATE pm_import_runs "
    "   SET state = 'discarded', updated_at = now(), finished_at = now() "
    " WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    "   AND state IN ('uploaded', 'planned') "
    "RETURNING *"
)
LOAD_RUN_SQL = (
    "SELECT * FROM pm_import_runs "
    " WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid)"
)
#: Guarded by state. The route checks the state when it loads the run, then
#: parses for seconds with no session open. A run that moved on in that window
#: (to ``applying`` in I-3, or ``discarded`` by a newer upload) must not be
#: dragged back to ``planned``: that could start a second writer in one tree.
SAVE_MAPPING_SQL = (
    "UPDATE pm_import_runs "
    "   SET mapping = CAST(:mapping AS jsonb), plan = CAST(:plan AS jsonb), "
    "       state = 'planned', updated_at = now() "
    " WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    "   AND state IN ('uploaded', 'planned') "
    "RETURNING *"
)
#: §7.4 — one WRITER per organization. The start takes this transaction lock,
#: so two applies from one organization cannot both pass the busy check.
LOCK_ORG_SQL = "SELECT pg_advisory_xact_lock(hashtextextended('pm_import:' || :org, 0))"
BUSY_SQL = (
    "SELECT id FROM pm_import_runs "
    " WHERE organization_id = CAST(:org AS uuid) AND state = 'applying' "
    "   AND id <> CAST(:id AS uuid) AND heartbeat_at > now() - interval '120 seconds'"
)
#: `planned` starts; `applying` with a stale heartbeat RESUMES (§7.3). A fresh
#: heartbeat means a writer is alive, and the UPDATE matches nothing.
#: It also writes a new LEASE into `progress.lease`. Every write the job makes
#: names the lease, so a writer that outlived its heartbeat loses its next
#: write and stops (``import_writer`` module docstring).
START_SQL = (
    "UPDATE pm_import_runs "
    "   SET state = 'applying', heartbeat_at = now(), updated_at = now(), "
    "       progress = jsonb_set(jsonb_set(progress, '{lease}', to_jsonb(CAST(:lease AS text))), "
    # The FIRST apply, kept on a resume: a discard reads when this run wrote.
    "                            '{started_at}', coalesce(progress->'started_at', to_jsonb(now()))) "
    " WHERE id = CAST(:id AS uuid) AND organization_id = CAST(:org AS uuid) "
    "   AND (state = 'planned' OR (state = 'applying' AND "
    "        (heartbeat_at IS NULL OR heartbeat_at < now() - interval '120 seconds'))) "
    "RETURNING *"
)
#: A `group:<slug>` grant must name a group of THIS organization.
GROUP_EXISTS_SQL = (
    "SELECT 1 FROM org_group WHERE organization_id = CAST(:org AS uuid) AND slug = :slug"
)

#: A new upload of a workspace an earlier import already wrote starts from
#: THAT import's choices: people, statuses, target, grant (§6.9). Without it,
#: an update would start from the proposals, and a person the admin mapped by
#: hand last time would read as "unmapped".
INHERIT_MAPPING_SQL = (
    "SELECT id, mapping, plan FROM pm_import_runs "
    " WHERE organization_id = CAST(:org AS uuid) AND source = :source "
    "   AND state IN ('done', 'failed', 'applying') AND id::text = ANY(:runs) "
    " ORDER BY created_at DESC LIMIT 1"
)

#: §7.4 — one open run per organization. A new upload discards the open one,
#: and its files go with it. Without this, an admin could fill the shared disk
#: one 250 MB upload at a time, and every tenant would go down with it.
SUPERSEDE_OPEN_RUNS_SQL = (
    "UPDATE pm_import_runs "
    "   SET state = 'discarded', updated_at = now(), finished_at = now() "
    " WHERE organization_id = CAST(:org AS uuid) "
    "   AND state IN ('uploaded', 'planned') AND id <> CAST(:id AS uuid) "
    "RETURNING id"
)


def import_enabled() -> bool:
    return (os.environ.get(IMPORT_FLAG) or "").strip().lower() in _TRUTHY


async def require_import_enabled() -> None:
    """404 while the flag is off: a dark feature does not announce itself."""
    if not import_enabled():
        raise HTTPException(status_code=404, detail="Not Found")


_GATES = [Depends(require_import_enabled), require_permission(IMPORT_PERMISSION)]


def import_dir() -> Path:
    return Path(os.environ.get(IMPORT_DIR_ENV) or DEFAULT_IMPORT_DIR)


# ── the routes ──────────────────────────────────────────────────────────────


#: The refusal when the body arrived shorter than the browser sent it.
CUT_SHORT = (
    "The upload arrived incomplete, so nothing was read. Upload the file again. "
    "If it is larger than 9.5 MB, export one space at a time."
)


@router.post("/import/runs", status_code=201, dependencies=_GATES)
async def create_import_run(
    # Optional so that a body cut short reaches THIS route's refusal, and not
    # FastAPI's bare "Field required": a cut single file loses its part.
    files: Annotated[list[UploadFile] | None, File()] = None,
    user: UserContext = Depends(get_current_user),
    expected_files: Annotated[int | None, Form()] = None,
    expected_bytes: Annotated[int | None, Form()] = None,
) -> dict[str, Any]:
    """Upload one or more export files. Parse them, plan with the proposals,
    and store the run. Writes no ``pm_*`` row.

    A new upload DISCARDS the organization's open run, if any (§7.4). The
    admin works on one import at a time, and the disk holds one per
    organization at most."""
    # Lowercased: the column CHECKs it, and a mixed-case session email would
    # otherwise turn every upload into a 500 (watchers.py does the same).
    email = actor(user).strip().lower()
    if not files:
        # No file and no trailing fields is a body the proxy cut before the
        # first part ended. No file WITH the fields is a request with none.
        detail = CUT_SHORT if expected_files is None else "Choose at least one export file."
        raise HTTPException(status_code=400, detail=detail)
    if len(files) > MAX_FILES:
        raise HTTPException(status_code=400, detail=f"Upload at most {MAX_FILES} files at once.")

    uploads: list[tuple[str, bytes]] = []
    for upload in files:
        raw = await upload.read(MAX_FILE_BYTES + 1)
        if not raw:
            raise HTTPException(status_code=400, detail=f"{upload.filename or 'A file'} is empty.")
        if len(raw) > MAX_FILE_BYTES:
            raise HTTPException(
                status_code=413,
                detail=f"{upload.filename or 'A file'} is larger than {MAX_FILE_BYTES // (1024 * 1024)} MB. "
                "Export one space at a time.",
            )
        uploads.append((_safe_name(upload.filename), raw))

    # The Next proxy in front of this route cuts a body at 10 MiB with only a
    # log line, and the multipart parser drops a part with no closing
    # boundary in silence. So the wizard sends these two fields AFTER the
    # files: a cut body loses them, and a run from part of an export is
    # refused instead of planned (§7.4, the I-7 review).
    if (
        expected_files is None
        or expected_bytes is None
        or expected_files != len(uploads)
        or expected_bytes != sum(len(raw) for _, raw in uploads)
    ):
        raise HTTPException(status_code=400, detail=CUT_SHORT)

    source = detect_source(uploads)
    bundle = await _parse(source, uploads)

    run_id = str(uuid.uuid4())
    organization_id: str | None = None
    try:
        async with _tenant_session() as db:
            vis = await resolve_visibility(db, user)
            organization_id = require_organization(vis)
            mapping, inherited = await _inherited_mapping(db, organization_id, bundle)
            # The facts ask the writer whether this run continues (I-4), so
            # the plan's `continues` and its status names agree (I-10).
            facts = await _facts(
                db,
                bundle,
                mapping,
                vis,
                organization_id,
                run_id=run_id,
                file_hashes=[_sha256(raw) for _, raw in uploads],
            )
            # A person mapped last time who has left since falls back to the
            # proposal; the plan must not open with an error the admin did
            # not cause.
            mapping.people = usable_people(mapping.people, facts["directory"])
            mapping = usable_choices(bundle, mapping)
            plan = build_plan(bundle, mapping, **facts)
            plan["inherited_from"] = inherited

            stored = _store(organization_id, run_id, uploads)
            superseded = [
                str(r.id)
                for r in (
                    await db.execute(
                        text(SUPERSEDE_OPEN_RUNS_SQL), {"org": organization_id, "id": run_id}
                    )
                ).fetchall()
            ]
            row = (
                await db.execute(
                    text(INSERT_RUN_SQL),
                    {
                        "id": run_id,
                        "org": organization_id,
                        "who": email,
                        "source": source,
                        "files": json.dumps(stored),
                        "mapping": mapping.model_dump_json(),
                        "plan": json.dumps(plan, default=str),
                    },
                )
            ).fetchone()
        # The session committed on exit. Only now are the old files orphans.
    except BaseException:
        # Covers the commit too: a failed commit leaves no row, so no file.
        if organization_id is not None:
            _discard_files(organization_id, run_id)
        raise
    assert organization_id is not None  # set before any row could exist
    for old in superseded:
        _discard_files(organization_id, old)
    _log.info(
        "projects.import.run_created",
        run_id=run_id,
        source=source,
        tasks=len(bundle.tasks),
        superseded=len(superseded),
    )
    return run_view(row)


@router.get("/import/runs", dependencies=_GATES)
async def list_import_runs(
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        organization_id = require_organization(vis)
        rows = (await db.execute(text(LIST_RUNS_SQL), {"org": organization_id})).fetchall()
    return {
        "runs": [
            {
                "id": str(r.id),
                "source": r.source,
                "state": r.state,
                "created_by": r.created_by,
                "created_at": _iso(r.created_at),
                "updated_at": _iso(r.updated_at),
                "finished_at": _iso(r.finished_at),
                "summary": _json(r.summary),
                # The written tasks, so the list can say what a run did.
                "tasks_written": int((_json(r.report) or {}).get("tasks_written") or 0),
                "discarded": (_json(r.report) or {}).get("discarded"),
                "discard_until": _iso(import_discard.discard_until(r)),
                "discardable": import_discard.discardable(r),
            }
            for r in rows
        ]
    }


@router.get("/import/runs/{run_id}", dependencies=_GATES)
async def get_import_run(
    run_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        row = await _load_run(db, run_id, require_organization(vis))
    return run_view(row)


@router.put("/import/runs/{run_id}/mapping", dependencies=_GATES)
async def save_import_mapping(
    run_id: str,
    mapping: ImportMapping,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Save the admin's choices and plan again. The plan is recomputed from the
    stored files, so it always matches what apply will read.

    Three steps, and the parse holds NO session: a large file takes seconds,
    and a pooled connection idle in a transaction for that long is the lock
    queue ``apply_migrations.sh`` records an outage from."""
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        organization_id = require_organization(vis)
        row = await _load_run(db, run_id, organization_id)
    if row.state not in EDITABLE_STATES:
        raise HTTPException(status_code=409, detail=_not_editable(row.state))

    bundle = await _parse(row.source, _read_files(organization_id, run_id, _json(row.files)))

    async with _tenant_session() as db:
        facts = await _facts(
            db,
            bundle,
            mapping,
            vis,
            organization_id,
            run_id=run_id,
            file_hashes=[str(f.get("sha256")) for f in (_json(row.files) or [])],
        )
        plan = build_plan(bundle, mapping, **facts)
        plan["inherited_from"] = (_json(row.plan) or {}).get("inherited_from")
        saved = (
            await db.execute(
                text(SAVE_MAPPING_SQL),
                {
                    "id": run_id,
                    "org": organization_id,
                    "mapping": mapping.model_dump_json(),
                    "plan": json.dumps(plan, default=str),
                },
            )
        ).fetchone()
    if saved is None:
        # The run moved on while the file was parsed.
        raise HTTPException(status_code=409, detail=_not_editable("no longer open"))
    return run_view(saved)


def _sha256(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


async def _continues(
    db: Any,
    organization_id: str,
    run_id: str,
    bundle: ImportBundle,
    mapping: ImportMapping,
    file_hashes: list[str],
) -> bool:
    """The writer's own reuse rule, asked before any write (I-4). Imported
    late: the writer imports this module."""
    from gateway.routes.projects.import_writer import continues_earlier

    return await continues_earlier(db, organization_id, run_id, bundle, mapping, file_hashes)


def _not_editable(state: str) -> str:
    return f"This import is {state} and cannot change. Upload the file again to start over."


@router.post("/import/runs/{run_id}/apply", status_code=202, dependencies=_GATES)
async def apply_import_run(
    run_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Start the writer, or resume a run whose writer died (§7.3). Answers
    202 at once; ``GET`` the run to follow ``progress`` and read ``report``."""
    from gateway.routes.projects import import_writer

    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        organization_id = require_organization(vis)
        row = await _load_run(db, run_id, organization_id)
        if row.state not in ("planned", "applying"):
            raise HTTPException(status_code=409, detail=_not_editable(row.state))
        plan = _json(row.plan) or {}
        if not plan.get("ready"):
            raise HTTPException(
                status_code=422,
                detail={"message": "Fix the mapping first.", "errors": plan.get("errors", [])},
            )
        grant = str((_json(row.mapping) or {}).get("grant") or "org")
        if grant.startswith("group:"):
            found = (
                await db.execute(
                    text(GROUP_EXISTS_SQL),
                    {"org": organization_id, "slug": grant.split(":", 1)[1]},
                )
            ).fetchone()
            if found is None:
                raise HTTPException(status_code=422, detail=f"There is no group {grant!r} here.")
        await db.execute(text(LOCK_ORG_SQL), {"org": organization_id})
        busy = (await db.execute(text(BUSY_SQL), {"org": organization_id, "id": run_id})).fetchone()
        if busy is not None:
            raise HTTPException(
                status_code=409, detail="Another import is running. Wait for it to finish."
            )
        lease = str(uuid.uuid4())
        started = (
            await db.execute(
                text(START_SQL), {"org": organization_id, "id": run_id, "lease": lease}
            )
        ).fetchone()
        if started is None:
            raise HTTPException(status_code=409, detail="This import is already running.")
    import_writer.start(organization_id, run_id, lease)
    _log.info("projects.import.apply_started", run_id=run_id, resumed=row.state == "applying")
    return run_view(started)


@router.post("/import/runs/{run_id}/discard", dependencies=_GATES)
@transient_as_409
async def discard_import_run(
    run_id: str,
    user: UserContext = Depends(get_current_user),
) -> dict[str, Any]:
    """Discard a run (§6.9). An open run is closed. A run that wrote removes
    exactly its own rows, or refuses with 409 and names what stops it. The
    409 carries ``{message, blocking}``."""
    async with acting_through("import"), _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        organization_id = require_organization(vis)
        row = await _load_run(db, run_id, organization_id)
        counts: dict[str, Any] = {}
        if row.state in ("uploaded", "planned"):
            saved = (
                await db.execute(text(DISCARD_OPEN_SQL), {"id": run_id, "org": organization_id})
            ).fetchone()
        elif row.state == "applying":
            raise HTTPException(
                status_code=409,
                detail="This import is running. Wait for it to end, or resume it, then discard.",
            )
        elif row.state == "discarded":
            raise HTTPException(status_code=409, detail="This import is already discarded.")
        else:
            try:
                saved, counts = await import_discard.discard_written_run(db, organization_id, row)
            except import_discard.DiscardRefused as refused:
                raise HTTPException(
                    status_code=409,
                    detail={"message": refused.message, "blocking": refused.blocking},
                ) from refused
        if saved is None:
            # The run moved on between the load and the write: a newer upload
            # closed the open run, or a second discard got there first.
            raise HTTPException(
                status_code=409,
                detail="This import changed while it was being discarded. Open it again to see where it stands.",
            )
    _discard_files(organization_id, run_id)
    _log.info("projects.import.discarded", run_id=run_id, **{k: v for k, v in counts.items()})
    return {**run_view(saved), "discarded": counts}


# ── parse ───────────────────────────────────────────────────────────────────


def detect_source(uploads: list[tuple[str, bytes]]) -> str:
    """Name the tool from the first file's header. Every file of one run must
    come from one tool."""
    found: set[str] = set()
    for name, raw in uploads:
        header = read_csv(decode(raw[:65536])[0].split("\n", 1)[0] + "\n").header
        matches = [slug for slug, adapter in ADAPTERS.items() if adapter.looks_like(header)]
        if not matches:
            raise HTTPException(
                status_code=422,
                detail=f"{name} is not an export this importer reads. "
                "Upload a ClickUp workspace export (Settings → Imports / Exports → Export).",
            )
        found.add(matches[0])
    if len(found) > 1:
        raise HTTPException(status_code=422, detail="Upload files from one tool per import.")
    return found.pop()


async def _parse(source: str, uploads: list[tuple[str, bytes]]) -> ImportBundle:
    adapter = ADAPTERS.get(source)
    if adapter is None:
        raise HTTPException(status_code=422, detail=f"Unknown source {source!r}.")
    try:
        # A 50 MB file is seconds of CPU. Off the event loop, so one upload
        # does not stall every other request on this worker.
        bundle: ImportBundle = await asyncio.to_thread(adapter.parse, uploads)
    except ValueError as err:
        raise HTTPException(status_code=422, detail=str(err)) from err
    if len(bundle.tasks) > MAX_TASKS:
        raise HTTPException(
            status_code=413,
            detail=f"The export holds {len(bundle.tasks)} tasks. One import takes at most "
            f"{MAX_TASKS}. Export one space at a time.",
        )
    return bundle


def usable_people(
    people: dict[str, str | None], directory: dict[str, str]
) -> dict[str, str | None]:
    """An inherited people mapping, case-blind and lowercased. A member who
    left the organization is dropped, so the person falls back to the
    proposal instead of opening the plan with an error."""
    out: dict[str, str | None] = {}
    for ref, member in people.items():
        if member is None:
            out[ref] = None
        elif member.strip().lower() in directory:
            out[ref] = member.strip().lower()
    return out


async def _inherited_mapping(
    db: Any, organization_id: str, bundle: ImportBundle
) -> tuple[ImportMapping, str | None]:
    """The mapping of the newest earlier run that wrote a task of this file,
    or the proposals when there is none."""
    from gateway.routes.projects.import_writer import CONTINUED_RUNS_SQL

    runs = [
        str(r.run_id)
        for r in (
            await db.execute(
                text(CONTINUED_RUNS_SQL),
                {
                    "org": organization_id,
                    "source": bundle.source,
                    "refs": [t.ref for t in bundle.tasks],
                },
            )
        ).fetchall()
    ]
    if not runs:
        return ImportMapping(), None
    row = (
        await db.execute(
            text(INHERIT_MAPPING_SQL),
            {"org": organization_id, "source": bundle.source, "runs": runs},
        )
    ).fetchone()
    if row is None:
        return ImportMapping(), None
    try:
        mapping = ImportMapping.model_validate(_json(row.mapping) or {})
    except ValueError:
        return ImportMapping(), None
    mapping.people = chosen_people(mapping.people, _json(row.plan) or {})
    return mapping, str(row.id)


def chosen_people(people: dict[str, str | None], earlier_plan: dict) -> dict[str, str | None]:
    """The earlier run's people mapping, less the "unassigned" it held only
    because it had nobody to propose (I-9).

    The wizard saves every row, so a person with no member was stored as
    ``None`` whether the admin chose it or not. Inherited as-is, that ``None``
    would beat the proposal for someone added to People since, and the
    re-import would never assign their tasks. A ``None`` stays only where the
    earlier plan DID propose a member: that one was the admin's choice."""
    proposed = {
        str(p.get("ref")): p.get("proposed")
        for p in (earlier_plan.get("people") or [])
        if isinstance(p, dict)
    }
    return {
        ref: member
        for ref, member in people.items()
        if member is not None or proposed.get(ref) is not None
    }


# ── the four reads the plan needs ───────────────────────────────────────────

#: Active members of THIS organization (§6.2 rule 3). The explicit tenant
#: predicate is the first lock, and RLS the second: `app_user.email` is
#: globally unique, and the picker must never offer another customer's person.
DIRECTORY_SQL = (
    "SELECT lower(email) AS email, coalesce(name, '') AS name FROM people "
    " WHERE status = 'active' AND coalesce(email, '') <> '' "
    "   AND organization_id = CAST(:org AS uuid)"
)
EXISTING_SQL = (
    "SELECT origin->>'external_id' AS ref FROM pm_tasks "
    " WHERE organization_id = CAST(:org AS uuid) "
    "   AND origin->>'kind' = 'import' AND origin->>'source' = :source "
    "   AND origin->>'external_id' = ANY(:refs)"
)
#: §11 Q-7 — the pre-D52 importer wrote ClickUp ids here. Read only, for the
#: skip. Nothing writes this column (D52.3).
LEGACY_SQL = (
    "SELECT clickup_id AS ref FROM pm_tasks "
    " WHERE organization_id = CAST(:org AS uuid) AND clickup_id = ANY(:refs)"
)


async def _facts(
    db: Any,
    bundle: ImportBundle,
    mapping: ImportMapping,
    vis: Any,
    organization_id: str,
    *,
    run_id: str | None = None,
    file_hashes: list[str] | None = None,
) -> dict[str, Any]:
    """Everything the pure plan needs from the database.

    I-10 (§6.3) adds three facts: the target status set, whether the run
    continues an earlier import, and the names that import gave each source
    status. The continuation needs the run's id and file hashes, which every
    route and the writer pass. Without them the plan reads as a new tree."""
    from gateway.routes.projects.import_writer import (
        continuation_facts,
        target_statuses,
    )

    refs = [t.ref for t in bundle.tasks]
    directory = {
        str(r.email): str(r.name)
        for r in (await db.execute(text(DIRECTORY_SQL), {"org": organization_id})).fetchall()
    }
    existing = {
        str(r.ref)
        for r in (
            await db.execute(
                text(EXISTING_SQL),
                {"org": organization_id, "source": bundle.source, "refs": refs},
            )
        ).fetchall()
    }
    legacy: set[str] = set()
    if bundle.source == clickup.SOURCE:
        legacy = {
            str(r.ref)
            for r in (
                await db.execute(
                    text(LEGACY_SQL),
                    {"org": organization_id, "refs": refs},
                )
            ).fetchall()
        }
    target_ok = True
    if mapping.target.kind == "existing" and mapping.target.project_id:
        target_ok = await _may_import_into(db, vis, mapping.target.project_id)
    continues = False
    earlier: dict[str, tuple[str, str]] = {}
    spaces: list[str] = []
    new_space_too = True
    renamed: dict[str, str] = {}
    if run_id is not None:
        # The writer asks with the CHOSEN bundle (I-8), so the plan does too.
        chosen = choose(bundle, mapping)
        hashes = list(file_hashes or [])
        continues = await _continues(db, organization_id, run_id, chosen, mapping, hashes)
        if continues:
            earlier, spaces, new_space_too, renamed = await continuation_facts(
                db, organization_id, run_id, chosen, mapping, hashes
            )
    # A run that continues reads the sets of the spaces it goes into again,
    # never the seed alone (the I-10 review, P2-b).
    statuses, reserved = await target_statuses(db, mapping, target_ok, spaces, new_space_too)
    return {
        "directory": directory,
        "existing_refs": existing,
        "legacy_refs": legacy,
        "target_ok": target_ok,
        "target_statuses": statuses,
        "continues": continues,
        "earlier_names": earlier,
        # The intake lanes of the target set: no import target takes their
        # names (the I-10 review, P1-b).
        "reserved_statuses": reserved,
        # A lane a member renamed since the earlier run, old name → name now.
        "renamed_statuses": renamed,
        # AROH-3d (task 4272): the product name in the text of each loss.
        "product": product_name(),
    }


async def _may_import_into(db: Any, vis: Any, project_id: str) -> bool:
    """An existing target must be a SPACE the admin can see, and not a
    private tree (§5.3)."""
    try:
        uuid.UUID(project_id)
        row = await load_visible_project(db, vis, project_id)
    except (ValueError, HTTPException):
        return False
    return (
        getattr(row, "parent_project_id", None) is None
        and getattr(row, "personal_owner", None) is None
        and getattr(row, "archived_at", None) is None
    )


async def _load_run(db: Any, run_id: str, organization_id: str) -> Any:
    try:
        uuid.UUID(run_id)
    except ValueError as err:
        raise HTTPException(status_code=404, detail="Import not found") from err
    row = (await db.execute(text(LOAD_RUN_SQL), {"id": run_id, "org": organization_id})).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Import not found")
    return row


# ── disk ────────────────────────────────────────────────────────────────────


def _safe_name(name: str | None) -> str:
    base = Path(name or "export.csv").name
    return (_SAFE_NAME.sub("_", base).strip(" .") or "export.csv")[:120]


def _run_dir(organization_id: str, run_id: str) -> Path:
    # Both parts are UUIDs the server chose, so the path cannot climb out.
    return import_dir() / str(uuid.UUID(organization_id)) / str(uuid.UUID(run_id))


def _store(
    organization_id: str, run_id: str, uploads: list[tuple[str, bytes]]
) -> list[dict[str, Any]]:
    folder = _run_dir(organization_id, run_id)
    folder.mkdir(parents=True, exist_ok=True)
    stored = []
    for index, (name, raw) in enumerate(uploads):
        disk_name = f"{index:02d}-{name}"
        (folder / disk_name).write_bytes(raw)
        stored.append(
            {
                "name": name,
                "disk_name": disk_name,
                "bytes": len(raw),
                "sha256": _sha256(raw),
            }
        )
    return stored


def _read_files(organization_id: str, run_id: str, files: Any) -> list[tuple[str, bytes]]:
    folder = _run_dir(organization_id, run_id)
    out = []
    for entry in files or []:
        path = folder / Path(str(entry.get("disk_name", ""))).name
        try:
            raw = path.read_bytes()
        except OSError as err:
            raise HTTPException(
                status_code=410,
                detail="The uploaded files for this import are gone. Upload again.",
            ) from err
        if hashlib.sha256(raw).hexdigest() != entry.get("sha256"):
            raise HTTPException(
                status_code=409, detail="An uploaded file changed on disk. Upload again."
            )
        out.append((str(entry.get("name") or path.name), raw))
    return out


def _discard_files(organization_id: str, run_id: str) -> None:
    shutil.rmtree(_run_dir(organization_id, run_id), ignore_errors=True)


# ── the response ────────────────────────────────────────────────────────────


def run_view(row: Any) -> dict[str, Any]:
    """A run as the client sees it. The disk path never leaves the server."""
    files = [
        {"name": f.get("name"), "bytes": f.get("bytes"), "sha256": f.get("sha256")}
        for f in (_json(row.files) or [])
    ]
    return {
        "id": str(row.id),
        "source": row.source,
        "state": row.state,
        "created_by": row.created_by,
        "created_at": _iso(row.created_at),
        "updated_at": _iso(row.updated_at),
        "finished_at": _iso(row.finished_at),
        "files": files,
        "mapping": _json(row.mapping),
        "plan": _json(row.plan),
        # The writer's cursor only. The lease and the node maps stay here.
        "progress": {
            "cursor": int((_json(getattr(row, "progress", None)) or {}).get("cursor") or 0)
        },
        "report": _json(getattr(row, "report", None)),
        # Until when the wizard may offer "Discard this import" (§6.9).
        "discard_until": _iso(import_discard.discard_until(row)),
        "discardable": import_discard.discardable(row),
    }


def _json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


def _iso(value: Any) -> str | None:
    return value.isoformat() if value is not None else None
