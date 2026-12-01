"""Projects · the GitHub repository of a project (WS-SF SF-7a, task 4380).

Spec: ``project-docs/specs/software_factory.md`` §4.2.1.

    GET    /projects/nodes/{id}/github-repo  → {project_id, connected, repository}
    PUT    /projects/nodes/{id}/github-repo  → link one repository
           body: {repo_id} (the screen) or {full_name} (the chat), not both
    DELETE /projects/nodes/{id}/github-repo  → clear the link

**Dark.** With ``GITHUB_APP_ENABLED`` off, or with the org off
``GITHUB_APP_ORGS``, each route answers 404, also to a member with no
``integrations:manage`` (:func:`require_repo_link_on` runs before the
permission). The org is the session's, never the request's (R5).

**Who.** The read needs a member who can open the project. Any other member gets
404. A write needs ``integrations:manage`` too. No answer names a project that
the member cannot open, and the 409 of a second link names no project and no
repository.

**The writes** are in ``gateway/github_issues.py``, the one writer of
``pm_github_repos``. A link asks GitHub for the repositories of the
installation, with no database session open. An unlink calls GitHub never.

``gateway.github_issues`` imports this package, so each import of it here is
inside a function.

Fence: ``tests/unit/test_github_repo_link_r8.py`` (R8).
"""

from __future__ import annotations

from typing import Any

from acb_auth import UserContext, get_current_user, require_permission
from acb_common import get_logger
from fastapi import Depends, HTTPException
from gateway.connections import github_app
from gateway.db import current_tenant
from gateway.routes.projects.core import _tenant_session, actor, resolve_visibility, router
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy.exc import IntegrityError

_log = get_logger("gateway.projects.github_repo")

#: The detail of a second link. It names no project and no repository.
LINK_TAKEN = "That repository or that project has a link already. Unlink it first."


class LinkedRepoOut(BaseModel):
    repo_id: int
    full_name: str
    issues_enabled: bool


class ProjectRepoOut(BaseModel):
    project_id: str
    #: The org has a live installation of the GitHub App.
    connected: bool
    repository: LinkedRepoOut | None


class ProjectRepoIn(BaseModel):
    """One repository, by its id or by ``owner/name``. Either one must be in
    the list of the installation."""

    model_config = ConfigDict(extra="forbid")
    repo_id: int | None = Field(default=None, ge=1, le=2**63 - 1, strict=True)
    full_name: str | None = Field(default=None, min_length=3, max_length=201)

    @model_validator(mode="after")
    def _one_name(self) -> ProjectRepoIn:
        if (self.repo_id is None) == (self.full_name is None):
            raise ValueError("Send repo_id or full_name, and not both.")
        return self

    def pick(self, listed: dict[int, dict[str, Any]]) -> dict[str, Any] | None:
        """The listed repository that this body names, or ``None``. GitHub
        compares names with no case."""
        if self.repo_id is not None:
            return listed.get(self.repo_id)
        wanted = str(self.full_name).strip().casefold()
        return next((repo for repo in listed.values()
                     if str(repo["full_name"]).casefold() == wanted), None)


def _organization(user: UserContext) -> str:
    """The bound tenant (R5)."""
    return str(current_tenant() or user.organization_id or "")


async def require_repo_link_on(user: UserContext = Depends(get_current_user)) -> None:
    """404 unless the GitHub App is on for the org of the session."""
    if not github_app.github_app_org_allowed(_organization(user)):
        raise HTTPException(status_code=404, detail="Not Found")


_ON = Depends(require_repo_link_on)
#: The ORDER is load-bearing: a dark route is a 404 also for a member with no
#: right to manage integrations.
_WRITE = [_ON, require_permission("integrations:manage")]


def _out(project_id: str, installation: int | None, row: Any) -> ProjectRepoOut:
    return ProjectRepoOut(
        project_id=project_id,
        connected=installation is not None,
        repository=None if row is None else LinkedRepoOut(
            repo_id=int(row.repo_id), full_name=str(row.full_name),
            issues_enabled=bool(row.issues_enabled),
        ),
    )


def _can_link(project: Any) -> None:
    """422 for a personal, archived or sealed project, and for a node that
    holds no tasks. Call it after the visibility load."""
    from gateway import github_issues

    refusal = github_issues.intake_refusal(project)
    if refusal is not None:
        raise HTTPException(
            status_code=422,
            detail=github_issues.REFUSAL_WORDS.get(refusal, "That project cannot link."))


@router.get(
    "/nodes/{project_id}/github-repo", response_model=ProjectRepoOut, dependencies=[_ON],
)
async def get_project_github_repo(
    project_id: str, user: UserContext = Depends(get_current_user),
) -> ProjectRepoOut:
    """The repository that links to one project, or none."""
    from gateway import github_issues

    org = _organization(user)
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        project = await github_issues.open_project(db, vis, project_id, lock_share=False)
        installation = await github_issues.current_installation(db, org)
        row = None
        if installation is not None:
            row = await github_issues.project_link(db, org, str(project.id), installation)
    return _out(str(project.id), installation, row)


@router.put(
    "/nodes/{project_id}/github-repo", response_model=ProjectRepoOut, dependencies=_WRITE,
)
async def set_project_github_repo(
    project_id: str,
    payload: ProjectRepoIn,
    user: UserContext = Depends(get_current_user),
) -> ProjectRepoOut:
    """Link one repository of the installation to one project (§4.2.1)."""
    from gateway import github_issues, github_sync
    from gateway.routes.github.connect import REPO_NOT_FOUND, installation_repositories

    org = _organization(user)
    member = actor(user).lower()
    # The project first, so GitHub is not asked for a project that is refused.
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        _can_link(await github_issues.open_project(db, vis, project_id, lock_share=False))
    installation = await github_sync.installation_of_org(org)
    if installation is None:
        raise HTTPException(status_code=404, detail=REPO_NOT_FOUND)
    # No session is open here. The installation must list the repository.
    live = payload.pick(await installation_repositories(installation))
    if live is None:
        raise HTTPException(status_code=404, detail=REPO_NOT_FOUND)
    repo_id = int(live["repo_id"])
    try:
        async with _tenant_session() as db:
            # The repo row first, then the project: the order of `apply_issue`.
            await github_issues.stored_repo_for_write(db, org, repo_id)
            vis = await resolve_visibility(db, user)
            project = await github_issues.open_project(db, vis, project_id)
            _can_link(project)
            if await github_issues.current_installation(db, org) != installation:
                raise HTTPException(status_code=404, detail=REPO_NOT_FOUND)
            row = await github_issues.link_project(
                db, org, project_id=str(project.id), repo_id=repo_id,
                installation_id=installation, full_name=live["full_name"],
            )
            if row is None:
                raise HTTPException(status_code=409, detail=LINK_TAKEN)
            answer = _out(str(project.id), installation, row)
    except IntegrityError as exc:
        # The project links to another repository.
        if github_issues.LINK_INDEX not in str(exc.orig):
            raise
        raise HTTPException(status_code=409, detail=LINK_TAKEN) from None
    from gateway.routes.integrations import audit_integration

    audit_integration(user, org, "github", action="github.repo.linked", member=member,
                      repo_id=repo_id, repo=live["full_name"],
                      project_id=answer.project_id)
    _log.info("github.repos.linked", actor=member, repo_id=repo_id,
              project_id=answer.project_id)
    return answer


@router.delete(
    "/nodes/{project_id}/github-repo", response_model=ProjectRepoOut, dependencies=_WRITE,
)
async def clear_project_github_repo(
    project_id: str, user: UserContext = Depends(get_current_user),
) -> ProjectRepoOut:
    """Clear the link. Each task and the intake project stay (§4.2.1)."""
    from gateway import github_issues

    org = _organization(user)
    member = actor(user).lower()
    async with _tenant_session() as db:
        vis = await resolve_visibility(db, user)
        # An archived project can be unlinked, so there is no `_can_link` here.
        project = await github_issues.open_project(db, vis, project_id, lock_share=False)
        installation = await github_issues.current_installation(db, org)
        cleared = await github_issues.unlink_project(db, org, str(project.id))
    from gateway.routes.integrations import audit_integration

    for row in cleared:
        audit_integration(user, org, "github", action="github.repo.unlinked", member=member,
                          repo_id=int(row.repo_id), repo=str(row.full_name),
                          project_id=str(project.id))
        _log.info("github.repos.unlinked", actor=member, repo_id=int(row.repo_id),
                  project_id=str(project.id))
    return _out(str(project.id), installation, None)
