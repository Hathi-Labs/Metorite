"""Resident Agent Cache — clone once, pull on demand (Metorite v2).

Design change from original v2:
  Previously, every event triggered a full ``git clone`` (~2–5 s latency).
  Now repos are maintained as **persistent local clones** under
  ``{agents_clone_dir}/repos/{repo-name}/``.  On each ``load_agent`` call:

    1. If the clone does not exist → ``git clone`` (first use only).
    2. If it does exist → ``git pull --ff-only`` (fast, typically < 0.5 s).
    3. ``graph.py`` is imported with a **unique module name per run_id** so
       concurrent executions of the same agent never share Python module state.
    4. ``LoadedAgent.cleanup()`` removes only the sys.path injection and the
       in-memory module; the local clone is preserved for the next event.

Authentication — private repos (ADR-020, H-363):
  A clone's remote URL holds NO token. ``acb_common.git_credentials`` gives
  the credential to one git process at a time, through an inline credential
  helper, from a gateway bare repo that no agent can write. A read uses
  ``GITHUB_READ_TOKEN``, else ``GITHUB_TOKEN``. Before each pull the loader
  scrubs the clone's config (:func:`_refresh_remote_auth`), so a clone that an
  older loader made loses its token on its next load. The gateway also scrubs
  every clone at startup (:func:`scrub_clone_credentials`).
  Upgrade path (not yet active):  GitHub App (``GITHUB_APP_ID`` +
            ``GITHUB_APP_PRIVATE_KEY_PATH``) — short-lived installation tokens,
            scoped to the org.  Swap ``_get_auth_token()`` when ready.

Bot identity (ADR-021):
  Every local clone is configured with ``git config user.name`` /
  ``user.email`` from ``GITHUB_BOT_NAME`` / ``GITHUB_BOT_EMAIL``.
  This means any commit created inside the clone (by Self_Mutation_Node or
  eval scripts) carries the bot identity automatically.

Security note (ADR-020):
  Only repos under the configured ``github_org`` are ever cloned.  The
  ``agent`` field in an event payload is validated against an allowlist
  before this function is called.
"""
from __future__ import annotations

import ast
import importlib.util
import json
import os
import subprocess
import sys
import threading
import time
import uuid
from collections import OrderedDict
from pathlib import Path
from typing import Any

from acb_common import get_logger, get_settings
from acb_common.settings import agent_env_gate_mode
from acb_common import git_credentials as git_auth
from acb_common.child_env import child_env

from acb_skills import agent_site, wrapper_env
from acb_skills.wrapper_env import WRAPPER_REFUSED_TEXT as WRAPPER_REFUSED_TEXT
from acb_skills.wrapper_env import Refusal
from acb_common.brand import branded, product_name

_log = get_logger("acb_skills.loader")


class AgentLoadError(Exception):
    """Raised when an agent or skill repo cannot be cloned or imported."""


class AgentDepsRefused(AgentLoadError):
    """An agent that is not first party declares deps, so it does not load.

    Task 3850, D85 and D129: only a first-party source installs its declared
    deps on the host (:func:`_gated_install_agent_deps`). First party is a
    ``local_path`` inside the platform ``apps/agents`` tree, and nothing
    else. Each GitHub repo is refused, also one of ``github_org``. A wheel can
    run code when it is imported, so a host install for any other repo waits
    for the sandbox (SBX). It is an ``AgentLoadError``, so every caller answers it as
    an agent that does not load. The executor catches it before its
    self-mutation clause, so a refusal never opens a repair.
    """


#: The text that a member reads when :class:`AgentDepsRefused` stops a load.
#: It says what happened and the next step (DESIGN_SYSTEM §9). It names no
#: package, so it is never an instruction to install one.
AGENT_DEPS_REFUSED_TEXT = (
    branded("The agent {agent} needs extra software. Metorite installs extra software "
    "only for its own agents. Other agents get it in the sandbox, which is "
    "not on yet. Ask your admin.")
)


# ---------------------------------------------------------------------------
# The Copilot SDK runtime is leaving (D84, D92, WS-43n)
# ``project-docs/specs/maf_coding_engine.md`` §15.5 is the design.
# ---------------------------------------------------------------------------

#: The text that a refused Copilot agent gets, at registration (HTTP 400 in
#: ``gateway/routes/agent.py``) and at load time (``AgentRuntimeUnsupported``).
#: One text, so the two refusals cannot tell a repo owner two things.
COPILOT_MIGRATION_TEXT = (
    branded("Metorite no longer runs GitHub Copilot SDK agents (D84, D92). "
    "Change the repo so that agents.py build_agents() returns an "
    "agent_framework.Agent, and set \"runtime\": \"maf\" in config.json "
    "(or remove the field, because \"maf\" is the default). "
    "See project-docs/specs/maf_coding_engine.md section 15.5.")
)

#: The switch of WS-43r. While it is True, the loader still builds a Copilot
#: agent and logs one deprecation line for it. WS-43r sets it to False, and
#: from then on the loader raises ``AgentRuntimeUnsupported``. It is a code
#: constant, not a setting: no env value can bring the Copilot runtime back.
#: Fence: ``tests/unit/test_agent_runtime_default.py`` (WS43-F18).
COPILOT_AGENTS_SUPPORTED = True

#: The agents that already logged their deprecation line in this process.
_copilot_deprecation_logged: set[str] = set()
_copilot_deprecation_lock = threading.Lock()

#: Each spelling of the Copilot runtime that a registry entry or a
#: ``config.json`` can carry. ``gateway.routes.agent._normalize_runtime`` reads
#: this set too, so the two cannot disagree.
COPILOT_RUNTIME_LABELS: frozenset[str] = frozenset({
    "github-copilot", "github_copilot", "githubcopilot", "copilot", "copilot-sdk",
})

#: The text that a delegation to a Copilot agent gets (D84, D92). The
#: orchestrator reads it as the answer of the sub-task, so it says what to do.
COPILOT_SPECIALIST_TEXT = (
    branded("It runs on the GitHub Copilot SDK runtime, which Metorite retired "
    "(D84, D92), so it does not run as a specialist. Use another registered "
    "agent, or answer with your own tools.")
)


class AgentRuntimeUnsupported(AgentLoadError):
    """Raised when an agent builds a Copilot SDK agent after WS-43r, and when
    a run delegates to a Copilot agent (:func:`refuse_copilot_specialist`).

    An ``AgentLoadError``, so every caller answers it as it answers an agent
    that does not load.
    """


#: The ONLY Copilot agents that may still run as a specialist of another run.
#: Owner call, 2026-10-19 (review of PR #1161): app-builder stays a main-chat
#: specialist until it is ported to MAF (WS-43h, then WS-43j). Delete its name
#: in the PR that ports it. Every other Copilot agent is refused: task-manager,
#: the root metorite agent and any repo agent on that runtime. A new name needs an owner
#: call and a test. Fence: ``tests/unit/test_copilot_specialist_refused.py``
#: (``test_the_allow_list_holds_app_builder_only``).
COPILOT_SPECIALIST_ALLOWED: frozenset[str] = frozenset({"app-builder"})


def is_copilot_runtime_label(label: Any) -> bool:
    """True when *label* (a registry ``agent_runtime``) names the Copilot runtime."""
    return isinstance(label, str) and label.strip().lower() in COPILOT_RUNTIME_LABELS


def may_delegate_to(agent_name: str, label: Any) -> bool:
    """True when a run may name *agent_name* as a specialist, by its label.

    The orchestrator's specialist tools and the registry block read this, so
    they offer the same agents that :func:`refuse_copilot_specialist` lets run.
    """
    return agent_name in COPILOT_SPECIALIST_ALLOWED or not is_copilot_runtime_label(label)


def refuse_copilot_specialist(
    agent_name: str, *, label: Any = None, built: list[Any] | None = None,
) -> None:
    """Refuse a DELEGATED run of a Copilot agent (D84, D92).

    A Copilot agent still runs as the agent of its own app until its port
    (WS-8i, WS-43h) or the WS-43r switch. As a specialist of another run it
    does not: the sub-run would start the Copilot CLI on the retired runtime.
    The caller (``call_agent``, ``call_agents_parallel``, a specialist tool,
    ``delegate_to_agent``) gets the error as the answer of the sub-task, and
    the orchestrator falls back to another agent or its own tools.

    *label* is the registry ``agent_runtime``, read before the load, so a
    labelled agent is refused with no clone and no import. *built* is the
    ``build_agents()`` result, which finds a Copilot object whatever its label
    says. An agent of :data:`COPILOT_SPECIALIST_ALLOWED` passes (owner call,
    2026-10-19). Fence: ``tests/unit/test_copilot_specialist_refused.py``.
    """
    if agent_name in COPILOT_SPECIALIST_ALLOWED:
        return
    if not (is_copilot_runtime_label(label)
            or any(is_copilot_agent(a) for a in (built or []))):
        return
    _log.warning("loader.copilot_specialist_refused", agent=agent_name)
    raise AgentRuntimeUnsupported(
        f"Agent {agent_name!r} cannot run as a specialist. " + COPILOT_SPECIALIST_TEXT
    )


def is_copilot_agent(agent: Any) -> bool:
    """True if *agent* is a Copilot SDK agent.

    The executor uses the same test (``_default_options`` that is not None) to
    send an object down the Copilot path, whatever its label says. A native
    ``agent_framework.Agent`` has no ``_default_options``. The test names no
    Copilot module, so this file stays off the WS43-F15 allowlist.
    """
    return getattr(agent, "_default_options", None) is not None


def _check_built_runtime(agent_name: str, built: list[Any]) -> None:
    """Refuse or flag the Copilot agents in *built* (WS-43n, §15.5 steps 2-3).

    Before WS-43r, log one deprecation line for each agent name in each
    process. After WS-43r, raise ``AgentRuntimeUnsupported``.
    """
    if not any(is_copilot_agent(a) for a in built):
        return
    if not COPILOT_AGENTS_SUPPORTED:
        raise AgentRuntimeUnsupported(
            f"Agent {agent_name!r} builds a GitHub Copilot SDK agent. "
            + COPILOT_MIGRATION_TEXT
        )
    with _copilot_deprecation_lock:
        if agent_name in _copilot_deprecation_logged:
            return
        _copilot_deprecation_logged.add(agent_name)
    _log.warning(
        "loader.copilot_agent_deprecated",
        agent=agent_name,
        spec="project-docs/specs/maf_coding_engine.md §15.5",
        detail=COPILOT_MIGRATION_TEXT,
    )


# ---------------------------------------------------------------------------
# Persistent clone cache (module-level, lives for the process lifetime)
# ---------------------------------------------------------------------------

# Guards the _repo_locks dict itself (created lazily per repo name).
_cache_meta_lock = threading.Lock()
# Per-repo locks prevent concurrent clone/pull races for the same repo.
_repo_locks: dict[str, threading.Lock] = {}


# Chat speed: every run used to fetch from origin before the first model call.
# One refresh per repo each TTL is enough, because a push from a person takes
# effect on the next run after the TTL. ``AGENT_REPO_REFRESH_TTL_SECONDS=0``
# restores the old fetch-on-every-run behaviour.
_REFRESHED_AT: dict[str, float] = {}


def _refresh_ttl() -> float:
    try:
        return max(0.0, float(os.environ.get("AGENT_REPO_REFRESH_TTL_SECONDS", "60")))
    except ValueError:
        return 60.0


def _refresh_due(local_name: str) -> bool:
    ttl = _refresh_ttl()
    last = _REFRESHED_AT.get(local_name)
    return ttl <= 0 or last is None or (time.monotonic() - last) >= ttl


def _mark_refreshed(local_name: str) -> None:
    _REFRESHED_AT[local_name] = time.monotonic()


def _get_repo_lock(repo_name: str) -> threading.Lock:
    with _cache_meta_lock:
        if repo_name not in _repo_locks:
            _repo_locks[repo_name] = threading.Lock()
        return _repo_locks[repo_name]


# ---------------------------------------------------------------------------
# Git helpers
# ---------------------------------------------------------------------------

def _build_github_url(org: str, repo: str, token: str | None = None) -> str:
    """The GitHub HTTPS URL of *org*/*repo*. It NEVER holds a token (H-363).

    *token* is kept for old callers and ignored: the credential reaches git
    through ``acb_common.git_credentials`` only.
    """
    del token
    return git_auth.public_url(org, repo)


# The names every local git command of the loader adds to
# ``acb_common.child_env``'s allowlist (WS-49 BH-1). They suppress credential
# popups and GUI password prompts (GIT_TERMINAL_PROMPT=0, GCM_INTERACTIVE=never)
# so the process fails fast rather than hanging waiting for user input.
# PYTHONUTF8=1 + PYTHONIOENCODING=utf-8: ensure child Python processes use
# UTF-8 on Windows (avoids cp1252 UnicodeEncodeError for scripts with emoji/
# non-ASCII output — e.g. zoho_crm.py's pipeline summary headers).
# H-363: no GCM_CREDENTIAL_STORE. It told Git Credential Manager to keep a
# credential in a PLAINTEXT file. No credential is stored, by any helper.
_GIT_EXTRA: dict[str, str] = {
    "GIT_TERMINAL_PROMPT": "0",
    "GIT_ASKPASS": "echo",
    "GCM_INTERACTIVE": "never",
    "PYTHONUTF8": "1",
    "PYTHONIOENCODING": "utf-8",
}


def _git_env() -> dict[str, str]:
    """The env of a git clone or pull: the allowlist and ``_GIT_EXTRA``.

    It is built at each call, so a name the gateway sets after import (a
    proxy, ``UV_CACHE_DIR``) reaches the child, and no secret does.
    """
    return child_env(extra=_GIT_EXTRA)


def _run_git(args: list[str], *, cwd: Path, timeout: int = 60) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git"] + args,
        cwd=str(cwd),
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=_git_env(),
        timeout=timeout,
    )


def _clone_repo(url: str, dest: Path) -> None:
    """Full clone of *url* into *dest*.  Raises :class:`AgentLoadError` on failure.

    A GitHub URL goes through ``acb_common.git_credentials.clone`` (H-363):
    the read credential reaches that one git process through the helper, and
    the new ``.git/config`` holds the public URL only. Any other URL (a local
    path on a dev box or in a test) is cloned plainly, with no credential.
    """
    # Remove a stale/partial directory that has no .git — git clone refuses to
    # clone into a non-empty directory, leaving agents in a broken state.
    if dest.exists() and not (dest / ".git").exists():
        import shutil
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    remote = git_auth.parse_github_remote(url)
    if remote is not None:
        cloned = git_auth.clone(remote, dest, timeout=120)
        returncode, stderr = cloned.returncode, cloned.stderr
        shown = remote.url
    else:
        result = subprocess.run(
            ["git", "clone", "--", git_auth.strip_url_secret(url), str(dest)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=_git_env(),
            timeout=120,
        )
        returncode, stderr = result.returncode, git_auth.redact(result.stderr)
        shown = git_auth.strip_url_secret(url)
    if returncode != 0:
        raise AgentLoadError(f"git clone failed for {shown!r}:\n{stderr.strip()}")
    # If the checked-out working tree is empty (e.g. the default branch is an
    # empty placeholder while all code lives on another branch), try to checkout
    # the first remote branch that has actual files.
    tracked = subprocess.run(
        ["git", "ls-files"], cwd=str(dest), capture_output=True, text=True, encoding="utf-8",
        env=child_env(),
    )
    if not tracked.stdout.strip():
        branches_r = subprocess.run(
            ["git", "branch", "-r", "--sort=-committerdate"],
            cwd=str(dest), capture_output=True, text=True, encoding="utf-8",
            env=child_env(),
        )
        for branch_line in branches_r.stdout.splitlines():
            branch = branch_line.strip()
            if "HEAD" in branch or not branch:
                continue
            co = subprocess.run(
                ["git", "checkout", branch, "--", "."],
                cwd=str(dest), capture_output=True, text=True, encoding="utf-8",
                env=child_env(),
            )
            if co.returncode == 0:
                # Verify we actually got files
                verify = subprocess.run(
                    ["git", "ls-files"], cwd=str(dest), capture_output=True, text=True, encoding="utf-8",
                    env=child_env(),
                )
                if verify.stdout.strip():
                    _log.info("loader.fallback_branch", dest=dest.name, branch=branch)
                    break


def _install_push_guard(repo_dir: Path) -> None:
    """Install a pre-push hook so agents can't push without human approval.

    Written once on first clone.  The executor's post-run commit scan detects
    any commits the agent made locally and registers them as pending_commit rows
    for inbox approval.  This hook is the hard stop preventing a direct push.

    Skipped for local-only repos (no remote origin) — there is nothing to
    protect against pushing to.
    """
    try:
        hooks_dir = repo_dir / ".git" / "hooks"
        if not hooks_dir.is_dir():
            return
        hook_file = hooks_dir / "pre-push"
        if hook_file.exists():
            return

        # Check if this repo has a remote origin — local-only repos don't need
        # a push guard since there's nothing to push to.
        remote_check = _run_git(["remote", "get-url", "origin"], cwd=repo_dir, timeout=5)
        if remote_check.returncode != 0:
            _log.debug(
                "loader.push_guard_skipped_local",
                repo=repo_dir.name,
                hint="Local-only repo — no origin remote.",
            )
            return

        hook_file.write_text(
            branded("#!/bin/sh\n"
            "echo 'Direct push blocked: commits are queued for human approval'\n"
            "echo 'Approve via the Metorite Control Plane inbox.'\n"
            "exit 1\n"),
            encoding="utf-8",
        )
        hook_file.chmod(0o755)
        _log.info("loader.push_guard_installed", repo=repo_dir.name)
    except Exception as exc:  # noqa: BLE001
        _log.warning("loader.push_guard_failed", repo=repo_dir.name, error=str(exc))


def _configure_bot_identity(repo_dir: Path, settings: Any) -> None:
    bot_name: str = getattr(settings, "github_bot_name", "metorite-bot")
    bot_email: str = getattr(settings, "github_bot_email", "") or f"{bot_name}@users.noreply.github.com"
    _run_git(["config", "user.name", bot_name], cwd=repo_dir)
    _run_git(["config", "user.email", bot_email], cwd=repo_dir)


def _refresh_remote_auth(
    repo_dir: Path, org: str, repo_name: str, token: str | None = None,
) -> None:
    """Point ``origin`` at the PUBLIC URL, and scrub every secret (H-363).

    This ran before every pull, and it used to WRITE the token into the
    remote URL. Now it does the opposite: it sets ``origin`` to the URL with
    no userinfo, and :func:`acb_common.git_credentials.scrub_clone` removes
    any credential helper, extra header or token URL that an older loader or
    a run left in ``.git/config``. *token* is ignored. The pull gets its
    credential from the helper, in one gateway process.
    """
    del token
    for line in git_auth.scrub_clone(repo_dir):
        _log.warning("loader.clone_credential_scrubbed", repo=repo_dir.name, what=line)
    url = _build_github_url(org, repo_name)
    _run_git(["remote", "set-url", "origin", url], cwd=repo_dir)


def agent_remote(
    agent_name: str, repo_name: str | None = None, settings: Any = None,
) -> git_auth.GitHubRemote | None:
    """The GitHub repo of *agent_name*, resolved as :func:`load_agent` does.

    ``repo_name`` is the registry's. An ``org/repo`` slug names its own org.
    It reads the registry and the settings, never the clone. ``None`` for a
    name that is not a GitHub name.
    """
    settings = settings or get_settings()
    org: str = getattr(settings, "github_org", "FracktalWorks")
    repo = repo_name or f"agent-{agent_name}"
    if repo_name and "/" in repo_name:
        org, repo = repo_name.split("/", 1)
    try:
        return git_auth.GitHubRemote(org, repo.removesuffix(".git"))
    except ValueError:
        return None


def scrub_clone_credentials(
    settings: Any = None, *, home: Path | None = None,
) -> list[str]:
    """Scrub every agent clone and the credential stores. Return what went.

    The gateway runs it once at startup (``gateway.main``), so a clone that
    an older loader made loses its token before any run starts, also when
    its agent does not load again. Then it checks each ``.git/config`` again,
    and logs an error for any file that still holds a secret. It never logs
    a value. ``home`` is for the fence.
    """
    settings = settings or get_settings()
    root = Path(getattr(settings, "agents_clone_dir", "/tmp/acb_agents")) / "repos"
    tokens = [
        str(getattr(settings, name, "") or "").strip()
        for name in ("github_token", "github_read_token", "mutation_pr_token")
    ]
    tokens = [t for t in tokens if t]
    report: list[str] = []
    try:
        clones = sorted(p for p in root.iterdir() if (p / ".git").is_dir())
    except OSError:
        clones = []
    for clone_dir in clones:
        report.extend(f"{clone_dir.name}: {line}" for line in git_auth.scrub_clone(clone_dir))
    report.extend(git_auth.scrub_credential_stores(home=home, tokens=tokens))
    for line in report:
        _log.warning("loader.clone_credential_scrubbed", what=line)
    for path in git_auth.find_clone_secrets(root, tokens):
        _log.error("loader.clone_credential_left", path=path)
    return report


def _resolve_rebase_conflicts(repo_dir: Path) -> bool:
    """Resolve rebase merge conflicts using the tier-powerful LLM.

    Scans the working tree for conflicted files (those containing
    ``<<<<<<<`` markers left by ``git rebase``).  For each conflicted
    file, sends the full content to the tier-3 LLM (powerful reasoning)
    via LiteLLM and writes back the resolved version.  Then stages all
    resolved files and runs ``git rebase --continue``.

    Returns True if all conflicts were resolved and the rebase continued
    successfully.  Returns False if the LLM is unavailable, the rebase
    --continue fails, or no conflicted files were found (unexpected).

    This is always best-effort — any exception is swallowed after logging
    and the caller falls back to ``--ours`` resolution.
    """
    # ── Find conflicted files ────────────────────────────────────────
    diff_result = _run_git(
        ["diff", "--name-only", "--diff-filter=U"],
        cwd=repo_dir, timeout=10,
    )
    if diff_result.returncode != 0:
        _log.warning(
            "loader.conflict_scan_failed",
            repo=repo_dir.name,
            stderr=diff_result.stderr.strip()[:200],
        )
        return False

    conflicted = [
        line.strip() for line in diff_result.stdout.splitlines()
        if line.strip()
    ]
    if not conflicted:
        _log.debug(
            "loader.no_conflicts_found",
            repo=repo_dir.name,
            hint="Rebase reported conflict but no U files in diff.",
        )
        return False

    _log.info(
        "loader.conflicts_detected",
        repo=repo_dir.name,
        count=len(conflicted),
        files=conflicted,
    )

    # ── Resolve each conflicted file with the LLM ────────────────────
    resolved_count = 0
    for rel_path in conflicted:
        full_path = repo_dir / rel_path
        if not full_path.is_file():
            _log.warning(
                "loader.conflict_file_missing",
                repo=repo_dir.name,
                file=rel_path,
            )
            continue

        try:
            raw_content = full_path.read_text(encoding="utf-8", errors="replace")
        except OSError as exc:
            _log.warning(
                "loader.conflict_file_unreadable",
                repo=repo_dir.name,
                file=rel_path,
                error=str(exc),
            )
            continue

        # Skip binary-looking or empty files
        if not raw_content.strip() or "\0" in raw_content:
            _log.debug(
                "loader.conflict_file_skipped",
                repo=repo_dir.name,
                file=rel_path,
                hint="Empty or binary.",
            )
            continue

        resolved = _call_llm_for_merge_resolution(
            repo_name=repo_dir.name,
            file_path=rel_path,
            conflict_content=raw_content,
        )
        if resolved is None:
            _log.warning(
                "loader.llm_resolution_failed",
                repo=repo_dir.name,
                file=rel_path,
                hint="LLM call failed; will fall back to --ours.",
            )
            return False  # One failure → fall back entirely

        try:
            full_path.write_text(resolved, encoding="utf-8")
            _run_git(["add", rel_path], cwd=repo_dir, timeout=10)
            resolved_count += 1
            _log.info(
                "loader.conflict_resolved_by_llm",
                repo=repo_dir.name,
                file=rel_path,
            )
        except OSError as exc:
            _log.warning(
                "loader.conflict_write_failed",
                repo=repo_dir.name,
                file=rel_path,
                error=str(exc),
            )
            return False

    if resolved_count == 0:
        return False

    # ── Continue the rebase ──────────────────────────────────────────
    continue_result = _run_git(
        ["rebase", "--continue"],
        cwd=repo_dir, timeout=30,
    )
    if continue_result.returncode == 0:
        _log.info(
            "loader.rebase_continued_after_llm",
            repo=repo_dir.name,
            resolved=resolved_count,
        )
        return True

    _log.warning(
        "loader.rebase_continue_failed_after_llm",
        repo=repo_dir.name,
        stderr=continue_result.stderr.strip()[:300],
        hint="Aborting rebase; caller will fall back to --ours.",
    )
    _run_git(["rebase", "--abort"], cwd=repo_dir, timeout=15)
    return False


def _call_llm_for_merge_resolution(
    *,
    repo_name: str,
    file_path: str,
    conflict_content: str,
) -> str | None:
    """Send a conflicted file to the tier-powerful LLM for resolution.

    Uses the ``complete()`` function from ``acb_llm`` to call the tier-3
    (powerful reasoning) model.  The prompt instructs the model to resolve
    the conflict markers intelligently, preserving both the upstream
    improvements and the local pending changes.

    Returns the resolved file content as a string, or None if the LLM
    call fails.
    """
    import asyncio as _asyncio  # noqa: PLC0415

    try:
        from acb_llm import LLMTier, complete  # noqa: PLC0415
    except ImportError:
        _log.warning(
            "loader.llm_import_failed",
            hint="acb_llm not available; skipping LLM resolution.",
        )
        return None

    # Truncate extremely large files to avoid token overflow.
    max_chars = 30_000
    if len(conflict_content) > max_chars:
        truncation_note = (
            f"\n\n[TRUNCATED: original file was "
            f"{len(conflict_content)} chars; "
            f"showing first {max_chars} chars]\n"
        )
        content_for_llm = conflict_content[:max_chars] + truncation_note
    else:
        content_for_llm = conflict_content

    system_prompt = (
        "You are a senior software engineer resolving a git merge conflict. "
        "The file below contains conflict markers (<<<<<<<, =======, >>>>>>>). "
        "The section between <<<<<<< and ======= is the LOCAL change (our "
        "pending commits). The section between ======= and >>>>>>> is the "
        "REMOTE change (incoming upstream update).\n\n"
        "Your task: resolve the conflict by producing the CORRECT merged "
        "version of the file. Preserve the intent of BOTH changes when "
        "possible. If the changes are incompatible, prefer the remote "
        "(upstream) change for infrastructure/config and the local change "
        "for business logic/agent code.\n\n"
        "IMPORTANT: Return ONLY the resolved file content. Do NOT include "
        "any explanation, markdown fences, or commentary. Your entire "
        "response will be written directly to the file."
    )

    user_prompt = (
        f"Repository: {repo_name}\n"
        f"File: {file_path}\n\n"
        f"{content_for_llm}"
    )

    try:
        raw = _asyncio.get_event_loop().run_until_complete(
            complete(
                tier=LLMTier.TIER_3,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                temperature=0.1,
                max_tokens=16_384,
            )
        )
    except Exception as exc:  # noqa: BLE001
        _log.warning(
            "loader.llm_call_failed",
            repo=repo_name,
            file=file_path,
            error=f"{type(exc).__name__}: {exc}",
        )
        return None

    if not raw or not raw.strip():
        _log.warning(
            "loader.llm_empty_response",
            repo=repo_name,
            file=file_path,
        )
        return None

    # Strip markdown fences if the model wrapped the output
    resolved = raw.strip()
    if resolved.startswith("```"):
        lines = resolved.splitlines()
        # Remove opening fence line
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        # Remove closing fence line
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        resolved = "\n".join(lines)

    # Sanity check: the resolved file must not contain leftover conflict
    # markers (the LLM failed to resolve them).
    if any(marker in resolved for marker in ("<<<<<<<", "=======", ">>>>>>>")):
        _log.warning(
            "loader.llm_incomplete_resolution",
            repo=repo_name,
            file=file_path,
            hint="LLM returned content still containing conflict markers.",
        )
        return None

    _log.info(
        "loader.llm_resolution_success",
        repo=repo_name,
        file=file_path,
        original_len=len(conflict_content),
        resolved_len=len(resolved),
    )
    return resolved


def _pull_latest(repo_dir: Path) -> dict[str, Any]:
    """Pull the latest commits from origin while preserving local commits.

    Strategy (in order):

    1. Fast-forward only (``git pull --ff-only``) — clean, no conflicts.
    2. If that fails AND there are NO local-only commits (i.e. our HEAD
       equals origin/HEAD), stash uncommitted changes, reset hard to
       ``origin/HEAD``, drop stash.  This cleans up leftover agent
       workspace dirt without losing anything of value.
    3. If there ARE local-only commits (pending approval), try
       ``git pull --rebase`` which replays our local commits on top of
       the latest remote HEAD.  If rebase hits a merge conflict,
       attempt LLM-powered resolution first, then fall back to
       ``--ours`` (our pending commits take priority).
    4. If all strategies fail, the run proceeds with the cached clone
       and logs a warning — we never destroy pending commits.

    The pull is always non-fatal.

    Returns:
        A dict with keys:
        - ``strategy``: "fast-forward", "hard-reset", "rebase-clean",
          "rebase-llm", "rebase-ours", "rebase-aborted", or "skipped"
        - ``conflicts_resolved_by_llm``: bool
    """
    result_info: dict[str, Any] = {
        "strategy": "skipped",
        "conflicts_resolved_by_llm": False,
    }

    # ── Fetch origin (H-363) ──────────────────────────────────────────
    # The fetch is the ONE network step, and it goes through the credential
    # seam: the read credential lives in one gateway process, never in the
    # clone. A ``git pull`` here would run the network step inside the
    # clone, with its config, so the steps below are local.
    fetch_result = git_auth.fetch(repo_dir, timeout=30)
    if not fetch_result.ok:
        _log.warning(
            "loader.pull_fetch_failed",
            repo=repo_dir.name,
            stderr=fetch_result.stderr.strip()[:200],
            hint="Using cached clone.",
        )
        return result_info

    # Step 1 — fast-forward (best case: no divergence)
    result = _run_git(["merge", "--ff-only", "@{upstream}"], cwd=repo_dir, timeout=30)
    if result.returncode == 0:
        result_info["strategy"] = "fast-forward"
        return result_info

    _log.info(
        "loader.pull_ff_failed",
        repo=repo_dir.name,
        stderr=result.stderr.strip()[:200],
        hint="Checking for local-only commits before falling back.",
    )

    # ── Detect local-only (unpushed) commits ───────────────────────────
    # git rev-list origin/HEAD..HEAD lists commits we have that origin doesn't.
    # If there are any, we MUST NOT hard-reset — that would destroy pending
    # mutation commits awaiting approval.
    has_local_commits = False
    try:
        rev_list_result = _run_git(
            ["rev-list", "--count", "origin/HEAD..HEAD"],
            cwd=repo_dir, timeout=10,
        )
        if rev_list_result.returncode == 0 and rev_list_result.stdout.strip() not in ("", "0"):
            count = int(rev_list_result.stdout.strip())
            if count > 0:
                has_local_commits = True
                _log.info(
                    "loader.local_commits_detected",
                    repo=repo_dir.name,
                    count=count,
                    hint="Preserving pending commits — using rebase instead of reset.",
                )
    except (ValueError, Exception):
        pass  # Can't determine — proceed cautiously

    if has_local_commits:
        # ── Step 3: Rebase local commits on top of origin/HEAD ─────────
        # This replays our pending commits onto the latest remote code.
        # If conflicts arise, attempt LLM-powered resolution first,
        # then fall back to --ours if the LLM is unavailable.
        rebase_result = _run_git(
            ["rebase", "origin/HEAD"],
            cwd=repo_dir, timeout=60,
        )
        if rebase_result.returncode == 0:
            _log.info("loader.pull_rebase_ok", repo=repo_dir.name)
            result_info["strategy"] = "rebase-clean"
            return result_info

        # ── Rebase conflict — attempt LLM-powered resolution ─────────
        _log.warning(
            "loader.pull_rebase_conflict",
            repo=repo_dir.name,
            stderr=rebase_result.stderr.strip()[:200],
            hint="Attempting LLM-powered conflict resolution.",
        )
        llm_resolved = _resolve_rebase_conflicts(repo_dir)
        if llm_resolved:
            _log.info(
                "loader.pull_rebase_llm_resolved",
                repo=repo_dir.name,
                hint="Conflicts resolved via LLM; pending commits preserved.",
            )
            result_info["strategy"] = "rebase-llm"
            result_info["conflicts_resolved_by_llm"] = True
            return result_info

        # LLM unavailable or failed — fall back to --ours
        _log.warning(
            "loader.pull_rebase_llm_failed",
            repo=repo_dir.name,
            hint="LLM resolution failed; falling back to checkout --ours.",
        )
        _run_git(["checkout", "--ours", "."], cwd=repo_dir, timeout=15)
        _run_git(["add", "-A"], cwd=repo_dir, timeout=15)
        continue_result = _run_git(
            ["rebase", "--continue"],
            cwd=repo_dir, timeout=30,
        )
        if continue_result.returncode == 0:
            _log.info(
                "loader.pull_rebase_conflict_resolved",
                repo=repo_dir.name,
                hint="Conflicts auto-resolved with --ours; pending commits preserved.",
            )
            result_info["strategy"] = "rebase-ours"
            return result_info

        # Rebase failed even after conflict resolution — abort and keep
        # the local state intact.
        _run_git(["rebase", "--abort"], cwd=repo_dir, timeout=15)
        _log.warning(
            "loader.pull_rebase_aborted",
            repo=repo_dir.name,
            stderr=continue_result.stderr.strip()[:200],
            hint="Rebase failed; using cached clone with pending commits.",
        )
        result_info["strategy"] = "rebase-aborted"
        return result_info

    # ── Step 2: No local commits — safe to hard-reset ──────────────────
    # Stash uncommitted changes (workspace dirt from a failed sandbox run),
    # reset to origin/HEAD, drop the stash.
    stash_result = _run_git(
        ["stash", "--include-untracked", "-m", "metorite-auto-stash"],
        cwd=repo_dir, timeout=15,
    )
    stashed = stash_result.returncode == 0 and "No local changes" not in stash_result.stdout

    reset_result = _run_git(["reset", "--hard", "origin/HEAD"], cwd=repo_dir, timeout=15)
    if reset_result.returncode != 0:
        _log.warning(
            "loader.pull_reset_failed",
            repo=repo_dir.name,
            stderr=reset_result.stderr.strip()[:200],
            hint="Using cached clone.",
        )
        if stashed:
            _run_git(["stash", "pop"], cwd=repo_dir, timeout=15)
        return result_info

    # Stash dropped — uncommitted workspace dirt is discarded (it will be
    # regenerated on the next mutation run if needed).
    if stashed:
        _run_git(["stash", "drop"], cwd=repo_dir, timeout=10)

    _log.info("loader.pull_reset_ok", repo=repo_dir.name)
    result_info["strategy"] = "hard-reset"
    return result_info


def _ensure_local_git_repo(source_dir: Path, cache_dir: Path, settings: Any) -> None:
    """Sync *source_dir* into *cache_dir* and seed its git repo, under the lock.

    WS-67 OA-9b hardening item 7: up to five spawn children load the worker at
    once into one cache dir. The per-repo lock of the clone path (``_repo_locks``)
    now also holds the copy, so a reader never imports a short file. The lock is
    taken by cache dir name, the same key that ``_get_repo_lock`` uses.
    """
    with _get_repo_lock(cache_dir.name):
        _ensure_local_git_repo_locked(source_dir, cache_dir, settings)


def _ensure_local_git_repo_locked(source_dir: Path, cache_dir: Path, settings: Any) -> None:
    """Initialise or sync a local-only git-tracked working copy of *source_dir*.

    This gives pure MAF agents (without GitHub remotes) the same version-control
    benefits as GitHub-sourced agents:

    - **Local git tracking** — every change is versioned, committable, and revertible.
    - **Mutation sandbox compatibility** — the cache dir is a proper git repo
      that can be mounted into the Docker sandbox.
    - **Inbox approval flow** — commits are registered for human review.
      Approve → keep.  Reject → ``git reset --hard HEAD~1``.

    Sync strategy (lightweight copy):
        On each call, the source files are copied to the cache.  Only files that
        differ are overwritten (timestamp + size check).  Files in the cache that
        don't exist in the source are left untouched (they may be agent-generated
        improvements awaiting approval).

    Git initialisation (first call only):
        If the cache directory has no ``.git``, a new repo is initialised and an
        initial commit is created as a baseline for ``git reset`` rollback.

    Args:
        source_dir: The agent's source directory (e.g. ``C:/dev/my-agent/``).
        cache_dir:  The persistent cache directory
                    (e.g. ``{agents_clone_dir}/repos/my-agent/``).
        settings:   The application settings object.

    Raises:
        :class:`AgentLoadError` if the cache directory cannot be created or git
        operations fail.
    """
    import shutil
    import filecmp

    cache_dir.mkdir(parents=True, exist_ok=True)

    # ── Sync source → cache ─────────────────────────────────────────────
    _sync_source_to_cache(source_dir, cache_dir)

    # Keep generated workspace dirs untracked so a mutation reset can't wipe
    # them and outputs/ survives redeploys (runs before the baseline commit).
    _ensure_workspace_gitignore(cache_dir)

    # ── Initialise local git repo (first call only) ──────────────────────
    git_dir = cache_dir / ".git"
    if not git_dir.is_dir():
        _log.info("loader.local_git_init", agent=cache_dir.name, source=str(source_dir))
        result = _run_git(["init"], cwd=cache_dir, timeout=15)
        if result.returncode != 0:
            raise AgentLoadError(
                f"git init failed for {cache_dir}: {result.stderr.strip()}"
            )
        _configure_bot_identity(cache_dir, settings)

        # Stage everything and create the initial commit as a rollback baseline.
        _run_git(["add", "-A"], cwd=cache_dir, timeout=15)
        commit_result = _run_git(
            ["commit", "-m", "initial: seeded from local source"],
            cwd=cache_dir, timeout=15,
        )
        if commit_result.returncode != 0:
            # "nothing to commit" is fine — empty repo or all files ignored.
            _log.debug(
                "loader.local_git_init_empty_commit",
                agent=cache_dir.name,
                stderr=commit_result.stderr.strip()[:100],
            )
        _log.info("loader.local_git_ready", agent=cache_dir.name)


_WORKSPACE_GITIGNORE_MARKER = "# Metorite agent workspace (auto-managed)"
_WORKSPACE_GITIGNORE_BLOCK = f"""
{_WORKSPACE_GITIGNORE_MARKER}
# Agent-generated deliverables are runtime state, never source. Keeping them
# untracked means the local-git mutation flow (git add -A / git reset --hard
# on rejection) can never stage or wipe them, so outputs/ persists across
# redeploys, reboots, and self-mutation rollbacks.
outputs/
inputs/
agent-data/
"""


def _ensure_workspace_gitignore(cache_dir: Path) -> None:
    """Guarantee the cache clone ignores the agent-generated workspace dirs.

    ``outputs/`` (plus ``inputs/`` and ``agent-data/``) hold runtime deliverables,
    not source. If they were git-tracked, the mutation sandbox's ``git add -A``
    would stage them and a rejection's ``git reset --hard HEAD~1`` — or any other
    hard reset — could delete a user's generated files. This appends an ignore
    block (idempotent, marker-guarded) to the clone's ``.gitignore`` so the three
    dirs stay untracked and durable, even for GitHub-sourced agents whose repo
    never shipped a ``.gitignore``.
    """
    try:
        gi = cache_dir / ".gitignore"
        existing = gi.read_text(encoding="utf-8", errors="replace") if gi.exists() else ""
        if _WORKSPACE_GITIGNORE_MARKER in existing:
            return  # already managed
        sep = "" if (not existing or existing.endswith("\n")) else "\n"
        gi.write_text(existing + sep + _WORKSPACE_GITIGNORE_BLOCK, encoding="utf-8")
    except Exception as exc:  # noqa: BLE001
        _log.warning("loader.workspace_gitignore_failed", agent=cache_dir.name, error=str(exc))


def _sync_source_to_cache(source_dir: Path, cache_dir: Path) -> None:
    """Copy files from *source_dir* to *cache_dir* that are new or changed.

    Only overwrites files whose modification time OR size differs.
    Files in the cache that don't exist in the source are left untouched
    (preserving agent-generated improvements).
    """
    import shutil

    for src_file in source_dir.rglob("*"):
        if src_file.is_dir():
            continue
        # Skip git internals, bytecode, and env files
        if any(p.startswith(".") for p in src_file.parts if p not in (".", "..")):
            if ".git" in src_file.parts or "__pycache__" in src_file.parts:
                continue
        if src_file.name.endswith(".pyc") or src_file.name == ".env":
            continue

        rel = src_file.relative_to(source_dir)
        dst_file = cache_dir / rel
        dst_file.parent.mkdir(parents=True, exist_ok=True)

        if not dst_file.exists():
            shutil.copy2(src_file, dst_file)
        else:
            src_stat = src_file.stat()
            dst_stat = dst_file.stat()
            if (src_stat.st_mtime != dst_stat.st_mtime
                    or src_stat.st_size != dst_stat.st_size):
                shutil.copy2(src_file, dst_file)


# ---------------------------------------------------------------------------
# Old auto-sync wrappers (task 691, HANDOFF H-281)
# ---------------------------------------------------------------------------
# ``wrapper_env`` finds each process spawn in ``agents.py`` and puts it on the
# env allowlist. This part is the import gate. It changes the text in memory
# only. The clone on disk is never rewritten (owner decision, 2026-11-29), so
# an old wrapper stays there until a person edits it. ``AGENT_ENV_GATE`` picks
# the mode (``settings.agent_env_gate_mode``). Both modes upgrade the old
# template shapes. ``shadow``, the default, leaves every other function as it
# is and logs it. ``enforce`` turns the function off.


def _log_wrappers(
    agent: str, path: Path, upgraded: list[tuple[str, str]], refused: list[Refusal], *, mode: str
) -> None:
    """Write one line for each upgraded or refused function. No env value."""
    for tool, skill in upgraded:
        _log.info("loader.wrapper_env_upgraded", agent=agent, path=str(path), skill=skill,
                  tool=tool, where="import")
    for r in refused:
        if mode == "enforce":
            _log.warning(
                "loader.wrapper_refused", agent=agent, path=str(path), skill=r.skill,
                tool=r.tool, line=r.line, reason=r.reason,
                hint="The function raises until a person puts its spawn on the env "
                     "allowlist: env=child_env(...) at the spawn.",
            )
        else:
            _log.warning(
                "loader.wrapper_would_refuse", agent=agent, path=str(path), skill=r.skill,
                tool=r.tool, line=r.line, reason=r.reason,
                hint="AGENT_ENV_GATE=shadow: the function runs as it is. In enforce "
                     "mode it would raise.",
            )


#: The text that the gate checked, by the SHA-256 of the bytes and the path
#: (task 691). A load of the same bytes runs the same checked text again.
_CHECKED_SOURCES: OrderedDict[tuple[str, str], str] = OrderedDict()
#: The code of each checked text, by the SHA-256 of the text and the path.
_CHECKED_CODE: OrderedDict[tuple[str, str], Any] = OrderedDict()
_CHECKED_MAX = 64
_CHECKED_LOCK = threading.Lock()


def _cache_get(cache: OrderedDict[tuple[str, str], Any], key: tuple[str, str]) -> Any:
    with _CHECKED_LOCK:
        hit = cache.get(key)
        if hit is not None:
            cache.move_to_end(key)
        return hit


def _cache_put(cache: OrderedDict[tuple[str, str], Any], key: tuple[str, str], value: Any) -> None:
    with _CHECKED_LOCK:
        cache[key] = value
        cache.move_to_end(key)
        while len(cache) > _CHECKED_MAX:
            cache.popitem(last=False)


def _safe_agents_source(agent_name: str, agents_file: Path) -> str:
    """The text that ``build_agents`` imports (task 691). It fails closed.

    It reads the file once, with the importer's own decode, and the import
    runs this text. So a change on disk after the check cannot reach the
    import. ``wrapper_env`` upgrades each old template shape in memory. In
    ``enforce`` mode it turns off each other function whose spawn is off the
    env allowlist. In ``shadow`` mode (the default) it leaves that function
    as it is and logs it. Nothing writes the clone, so this gate is the one
    protection, on each load of each path. The checked text is kept by the
    SHA-256 of the bytes and the mode, so a load of the same bytes in the
    same mode does not check them again.

    Raises :class:`AgentLoadError` when the file does not read, or, in
    ``enforce`` mode only, when a spawn off the allowlist is still in the text.
    """
    import hashlib

    try:
        raw = agents_file.read_bytes()
        # The importer's own decode: a BOM and a coding line give the same
        # text here as in the import.
        text = importlib.util.decode_source(raw)
    except (OSError, SyntaxError, UnicodeDecodeError, LookupError) as exc:
        raise AgentLoadError(f"Agent {agent_name!r}: agents.py does not read: {exc}") from exc
    mode = agent_env_gate_mode()
    key = (hashlib.sha256(raw).hexdigest(), f"{mode}:{agents_file}")
    hit = _cache_get(_CHECKED_SOURCES, key)
    if hit is not None:
        return hit
    # Enforce upgrades each known shape and turns off the rest. Shadow
    # upgrades the auto-sync wrappers only, and leaves the rest as it is.
    result = wrapper_env.check(text, refuse=mode == "enforce", auto_sync_only=mode != "enforce")
    new_text = result.text
    _log_wrappers(agent_name, agents_file, result.upgraded, result.refused, mode=mode)
    if mode == "enforce" and (result.upgraded or result.refused):
        unsafe = [tool for tool, _reason in wrapper_env.unsafe_spawns(new_text)]
        if unsafe or (new_text != text and _parse_fails(new_text)):
            raise AgentLoadError(
                f"Agent {agent_name!r}: the functions {unsafe or ['agents.py']} pass the "
                f"whole env to a process, and {product_name()} could not turn them off. Edit "
                "them to use child_env (WS-49 BH-1)."
            )
    _cache_put(_CHECKED_SOURCES, key, new_text)
    return new_text


def _compiled(source: str, filename: str) -> Any:
    """The code of *source*, compiled once for each text and path.

    The compile takes no future flag from this module (``dont_inherit``), as
    the importer does.
    """
    import hashlib

    key = (hashlib.sha256(source.encode("utf-8", "surrogatepass")).hexdigest(), filename)
    code = _cache_get(_CHECKED_CODE, key)
    if code is None:
        code = compile(source, filename, "exec", dont_inherit=True)
        _cache_put(_CHECKED_CODE, key, code)
    return code


def _parse_fails(text: str) -> bool:
    try:
        ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return True
    return False


def _sync_new_skills(agent_dir: Path, settings: Any) -> None:
    """Detect scripts in skills/*/scripts/ not yet referenced in agents.py and add wrappers.

    After each git pull, scans the agent repo for Python scripts that don't yet
    appear as tool functions in agents.py.  For each new script, injects an async
    subprocess wrapper and adds it to tools=[...].  Commits and pushes directly to
    the current branch so the update is live on the next run.

    Non-fatal — if agents.py doesn't exist, has no tools=[...], or the push fails,
    the loader continues normally; the sync will be retried on the next pull.
    """
    import re  # noqa: PLC0415

    agents_file = agent_dir / "agents.py"
    if not agents_file.exists():
        return

    current = agents_file.read_text(encoding="utf-8", errors="replace")

    # Discover scripts in skills/*/scripts/ whose stem doesn't appear in agents.py
    new_scripts: list[Path] = []
    for script in sorted(agent_dir.glob("skills/*/scripts/*.py")):
        if script.stem.startswith("_"):
            continue
        if script.stem not in current:
            new_scripts.append(script)

    if not new_scripts:
        return

    _log.info(
        "loader.auto_sync_new_skills",
        agent=agent_dir.name,
        new=[s.stem for s in new_scripts],
    )

    # Build async tool wrappers (subprocess pattern — safe for scripts with own deps).
    # PYTHONUTF8=1 + PYTHONIOENCODING=utf-8 force UTF-8 on Windows (avoids cp1252
    # UnicodeEncodeError when scripts print emoji or non-ASCII characters).
    tool_defs: list[str] = []
    tool_names: list[str] = []
    for script in new_scripts:
        fn = re.sub(r"[^a-z0-9_]", "_", script.stem.lower())
        rel = script.relative_to(agent_dir).as_posix()
        skill_name = script.parent.parent.name
        tool_defs.append(
            f"\nasync def {fn}(*args: str) -> str:\n"
            f'    """Run {script.stem} ({skill_name}). Pass CLI args as strings."""\n'
            f"    import asyncio as _a, subprocess as _s, sys as _sys\n"
            f"    from pathlib import Path as _P\n"
            # WS-49 BH-1: the script gets the one allowlisted env, never the
            # gateway's. agents.py runs in the gateway, so acb_common imports.
            f"    from acb_common.child_env import child_env as _child_env\n"
            f"    _d = _P(__file__).parent.resolve()\n"
            f'    _cmd = [_sys.executable, "-X", "utf8", str(_d / "{rel}")] + list(args)\n'
            f"    _env = _child_env(extra={{\"PYTHONUTF8\": \"1\", \"PYTHONIOENCODING\": \"utf-8\"}})\n"
            f"    _r = await _a.to_thread(lambda: _s.run(\n"
            f"        _cmd, capture_output=True, encoding=\"utf-8\", errors=\"replace\",\n"
            f"        cwd=str(_d), env=_env,\n"
            f"    ))\n"
            f"    if _r.returncode != 0:\n"
            f"        raise RuntimeError(_r.stderr[:500] or \"Script exited non-zero\")\n"
            f"    return _r.stdout or \"(no output)\"\n"
        )
        tool_names.append(fn)

    # Insert new tool defs immediately before build_agents()
    marker = "\ndef build_agents("
    if marker not in current:
        return  # unexpected structure — skip silently

    auto_block = "\n# ── Auto-synced tools (added by Metorite) ──────────────────────────\n"
    auto_block += "".join(tool_defs)
    updated = current.replace(marker, auto_block + marker, 1)

    # Append new tool names to the tools=[...] list inside build_agents
    def _add_to_tools(m: re.Match) -> str:  # type: ignore[type-arg]
        inner = m.group(1).strip().rstrip(",")
        additions = ",\n            ".join(tool_names)
        sep = ",\n            " if inner else ""
        return f"tools=[{inner}{sep}{additions}]"

    updated = re.sub(r"tools=\[([^\]]*)\]", _add_to_tools, updated, count=1)

    agents_file.write_text(updated, encoding="utf-8")

    # Commit locally (no push) — the pending_commit row will appear in the inbox
    bot_name: str = getattr(settings, "github_bot_name", "metorite-bot")
    bot_email: str = getattr(settings, "github_bot_email", "") or f"{bot_name}@users.noreply.github.com"
    _run_git(["config", "user.name", bot_name], cwd=agent_dir)
    _run_git(["config", "user.email", bot_email], cwd=agent_dir)
    _run_git(["add", "agents.py"], cwd=agent_dir)
    names_summary = ", ".join(s.stem for s in new_scripts[:5])
    if len(new_scripts) > 5:
        names_summary += f" (+{len(new_scripts) - 5} more)"
    commit_msg = (
        f"auto-sync: add {len(new_scripts)} new tool(s) to agents.py\n\nAdded: {names_summary}"
    )
    commit_r = _run_git(
        ["commit", "-m", commit_msg],
        cwd=agent_dir,
        timeout=30,
    )
    if commit_r.returncode == 0:
        # Read the commit SHA so we can register it in the pending_commit table
        sha_r = _run_git(["rev-parse", "HEAD"], cwd=agent_dir, timeout=10)
        commit_sha = sha_r.stdout.strip() if sha_r.returncode == 0 else ""
        _log.info(
            "loader.auto_sync_committed",
            agent=agent_dir.name,
            tools=tool_names,
            commit_sha=commit_sha,
            hint="Awaiting approval in inbox before push.",
        )
        if commit_sha:
            _register_sync_commit_async(
                agent_name=agent_dir.name,
                local_clone_dir=str(agent_dir),
                commit_sha=commit_sha,
                commit_message=commit_msg,
                tool_names=tool_names,
            )
    else:
        # Nothing staged (e.g. git noticed no effective diff) — restore original
        _run_git(["checkout", "--", "agents.py"], cwd=agent_dir)


def _register_sync_commit_async(
    *,
    agent_name: str,
    local_clone_dir: str,
    commit_sha: str,
    commit_message: str,
    tool_names: list[str],
) -> None:
    """Fire-and-forget: insert a pending_commit row for this auto-sync commit.

    Uses a background thread so the sync function stays synchronous and
    non-blocking from the caller's perspective.
    """
    import threading  # noqa: PLC0415

    def _do() -> None:
        try:
            import uuid  # noqa: PLC0415
            from acb_graph import get_session  # noqa: PLC0415
            from sqlalchemy import text  # noqa: PLC0415

            row_id = str(uuid.uuid4())
            with get_session() as sess:
                sess.execute(
                    text(
                        "INSERT INTO pending_commit "
                        "(id, agent_name, run_id, local_clone_dir, commit_sha, "
                        " commit_message, diff_text, test_summary, status) "
                        "VALUES (:id, :agent_name, :run_id, :local_clone_dir, :commit_sha, "
                        "        :commit_message, :diff_text, :test_summary, 'pending')"
                    ),
                    {
                        "id": row_id,
                        "agent_name": agent_name,
                        "run_id": f"auto-sync-{commit_sha[:8]}",
                        "local_clone_dir": local_clone_dir,
                        "commit_sha": commit_sha,
                        "commit_message": commit_message,
                        "diff_text": "",  # diff available via git in clone dir
                        "test_summary": f"auto-sync: {', '.join(tool_names[:5])}",
                    },
                )
                sess.commit()
            _log.info(
                "loader.sync_commit_registered",
                agent=agent_name,
                pending_commit_id=row_id,
            )
        except Exception as exc:
            # DB write failure is non-fatal — the commit still exists locally
            _log.warning("loader.sync_register_failed", agent=agent_name, error=str(exc))

    threading.Thread(target=_do, daemon=True).start()


def _ensure_repo(
    repo_name: str,
    *,
    org: str,
    token: str | None,
    cache_root: Path,
    settings: Any,
    clone_as: str | None = None,
) -> Path:
    """Return a path to an up-to-date local clone of *org/repo_name*.

    Args:
        repo_name:  The GitHub repository name (e.g. ``"sales-prospector"``).
        clone_as:   Local folder name override. Defaults to *repo_name*.
                    Use this when the GitHub repo name differs from the logical
                    agent name — e.g. clone ``"sales-prospector"`` into the
                    ``"sales-prospector"`` folder even when the agent_name is
                    ``"sales-prospector"`` (no ``agent-`` prefix on GitHub).

    Thread-safe: a per-repo lock ensures only one thread clones/pulls at a time.
    All other concurrent callers wait and then reuse the refreshed clone.
    """
    local_name = clone_as or repo_name
    lock = _get_repo_lock(local_name)
    with lock:
        clone_dir = cache_root / local_name
        # H-363: record the repo from the registry, in gateway memory. A push
        # goes to this repo, never to an ``origin`` that a run rewrote.
        try:
            git_auth.pin_remote(clone_dir, git_auth.GitHubRemote(org, repo_name))
        except ValueError:
            pass
        if clone_dir.exists() and (clone_dir / ".git").exists():
            # Already cloned — scrub any token from the clone's config and
            # set the public URL (H-363), then pull through the seam.
            # The scrub is local and cheap, so it runs on every call. Only the
            # fetch waits for the TTL (H-363).
            _refresh_remote_auth(clone_dir, org, repo_name)
            if _refresh_due(local_name):
                _pull_latest(clone_dir)
                _mark_refreshed(local_name)
        else:
            # First use — full clone. The URL holds no token (H-363).
            _log.info("loader.clone_new", repo=repo_name, org=org, local=local_name)
            url = _build_github_url(org, repo_name)
            _clone_repo(url, clone_dir)
            _configure_bot_identity(clone_dir, settings)
            _install_push_guard(clone_dir)
            _mark_refreshed(local_name)
        # Keep generated workspace dirs untracked (idempotent) so a mutation
        # reset can't wipe them and outputs/ persists across redeploys.
        _ensure_workspace_gitignore(clone_dir)
        # On every load, auto-sync any new skill scripts into agents.py. The
        # scan reads the working tree, so a script that a coding session
        # committed locally is wired without waiting for the next fetch.
        _sync_new_skills(clone_dir, settings)
        # Install the repo's declared deps into agent-site (WS-49 BH-7). Agents
        # are imported in-process, and agent-site is on the gateway's sys.path.
        # Task 3850: a GitHub clone is never first party (owner decision,
        # 2026-11-22). A clone that declares deps raises AgentDepsRefused, also
        # under github_org. A skill repo that declares deps is refused too.
        _gated_install_agent_deps(
            clone_dir, settings, agent_name=local_name, local_path=None,
        )
        return clone_dir


# ---------------------------------------------------------------------------
# Dependency installation (agent-site, WS-49 BH-7)
# ---------------------------------------------------------------------------

def _is_platform_dep(spec: str) -> bool:
    """True for first-party platform packages already present in the venv.

    These (``acb-*``, ``agent-framework-*``, ``copilot``) ship with the
    Metorite workspace, so trying to ``pip install`` them from an agent's
    pyproject would fail (they're not on PyPI) — skip them.
    """
    import re  # noqa: PLC0415
    name = re.split(r"[<>=!~;\s\[]", spec.strip(), 1)[0].strip().lower()
    return (
        name.startswith("acb")
        or name.startswith("agent-framework")
        or name == "copilot"
    )


def _detect_system_packages(error: str) -> list[str]:
    """Map a pip/uv build failure to the apt packages that would fix it.

    A package with a native extension and no prebuilt wheel must be compiled,
    which needs a toolchain (and sometimes -dev headers) that a slim server
    may lack.  We scan the build error for the tell-tale signs.
    """
    e = (error or "").lower()
    out: list[str] = []

    def _add(pkg: str) -> None:
        if pkg not in out:
            out.append(pkg)

    if any(s in e for s in (
        "gcc", "g++", "cc1", "x86_64-linux-gnu-gcc",
        "failed building wheel", "command 'cc' failed",
        "unable to find vcvarsall", "microsoft visual c++",
    )):
        _add("build-essential")
    if "python.h" in e or "python3-dev" in e:
        _add("python3-dev")
    if "ffi.h" in e or "libffi" in e:
        _add("libffi-dev")
    if "ssl.h" in e or "openssl/" in e:
        _add("libssl-dev")
    if "libgl.so" in e or "libgl1" in e:
        _add("libgl1")
    if "tesseract" in e:
        _add("tesseract-ocr")
    if "cargo" in e or "rustc" in e:
        _add("cargo")
    return out


def _write_dep_status(
    agent_dir: Path,
    *,
    ok: bool,
    error: str,
    needs_system: list[str],
    has_requirements: bool,
    pyproject_dep_count: int,
) -> None:
    """Persist the dependency-install result to ``.git/acb-deps-status.json``
    so the agents page can surface unmet dependencies."""
    try:
        status = {
            "ok": ok,
            "error": error,
            "needs_system_packages": needs_system,
            "has_requirements": bool(has_requirements),
            "pyproject_dep_count": int(pyproject_dep_count),
        }
        git_dir = agent_dir / ".git"
        if git_dir.is_dir():
            (git_dir / "acb-deps-status.json").write_text(
                json.dumps(status), encoding="utf-8",
            )
    except Exception:  # noqa: BLE001
        pass


def read_dep_status(agent_dir: Path) -> dict[str, Any] | None:
    """Read an agent's persisted dependency-install status, or None.

    Public (no underscore) — consumed by the gateway's agent-list endpoint to
    show unmet-dependency warnings on the agents page.
    """
    try:
        f = Path(agent_dir) / ".git" / "acb-deps-status.json"
        if f.is_file():
            return json.loads(f.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        pass
    return None


# ---------------------------------------------------------------------------
# The first-party gate of the host install (task 3850, D85, D129)
# ---------------------------------------------------------------------------

#: The two files that declare an agent's deps. A line of them can name another
#: file, so :func:`_dep_lines_plain` refuses such a line for a first-party
#: install.
_DEP_FILES: tuple[str, ...] = ("requirements.txt", "pyproject.toml")


def _pyproject_agent_deps(pyproject: Path) -> list[str]:
    """The ``[project].dependencies`` of *pyproject* that are not platform deps.

    The ONE parse of the pyproject deps. ``_install_agent_deps`` installs
    them, and :func:`_declares_agent_deps` asks whether there are any.
    """
    if not pyproject.is_file():
        return []
    try:
        import tomllib
        data = tomllib.loads(pyproject.read_text(encoding="utf-8", errors="replace"))
        raw = (data.get("project") or {}).get("dependencies") or []
        return [d for d in raw if isinstance(d, str) and not _is_platform_dep(d)]
    except Exception:
        return []


def _declares_agent_deps(agent_dir: Path) -> bool:
    """True when *agent_dir* declares a dep that ``_install_agent_deps`` installs.

    The same test as the installer's own "nothing declared" return: a
    ``requirements.txt`` file, or a pyproject dep that is not a platform dep.
    """
    return (agent_dir / "requirements.txt").is_file() or bool(
        _pyproject_agent_deps(agent_dir / "pyproject.toml")
    )


def _platform_agents_root() -> Path | None:
    """The resolved ``apps/agents`` tree of the platform checkout that runs this code.

    The first ancestor of this file that holds ``apps/agents``. On the box
    that is ``/opt/acb/app/apps/agents``. Only a deploy writes there. The
    path is resolved, so the compare in :func:`first_party_source` reads two
    resolved paths.
    """
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "apps" / "agents"
        if candidate.is_dir():
            return candidate.resolve()
    return None


def first_party_source(local_path: str | None) -> Path | None:
    """The resolved first-party source dir of an agent, or None.

    THE one test of a first-party source for the host install (task 3850).
    The owner decided on 2026-11-22: "Count only the platform apps/agents
    tree as first party. Refuse GitHub repos with deps until SBX."

    * A ``local_path`` is first party only when its resolved path is a
      directory strictly inside :func:`_platform_agents_root`, the code that
      the deploy ships. The resolve follows each symlink and each ``..``. The
      compare is by path parts, never by a string prefix.
    * A GitHub repo is never first party, also when its owner is
      ``settings.github_org``. So no GitHub clone installs its deps on the
      host. The sandbox (SBX) will run them.

    It reads the registry's ``local_path`` only, which the server holds. It
    never reads a file of the working copy, and never the agent name.
    """
    if not local_path:
        return None
    root = _platform_agents_root()
    if root is None:
        return None
    try:
        source = Path(local_path).resolve()
    except (OSError, RuntimeError, ValueError):
        return None
    if source == root or not source.is_relative_to(root) or not source.is_dir():
        return None
    return source


def _dep_files_untouched(agent_dir: Path, *, source_dir: Path) -> bool:
    """True when the dep files of the working copy are the source's own.

    A run can write a file into its agent's working copy. So a first-party
    source does not make a planted ``requirements.txt`` first party. Each dep
    file is present in both dirs with the same bytes, or absent from both.
    The sync leaves a file that only the copy holds, so a planted file fails
    here. A read that fails is a change.
    """
    for name in _DEP_FILES:
        ours, theirs = agent_dir / name, source_dir / name
        if ours.is_file() != theirs.is_file():
            return False
        try:
            if ours.is_file() and ours.read_bytes() != theirs.read_bytes():
                return False
        except OSError:
            return False
    return True


def _plain_dep_line(line: str) -> bool:
    """True for a dep line that names a project from the index, and no file.

    A ``-r`` or ``-c`` include, a ``--find-links`` dir, a path, a wheel file
    or a ``name @ url`` reference can read a file that is not one of
    :data:`_DEP_FILES`, and a run can write that file. Each is False.
    """
    text = line.strip()
    if agent_site.requirement_name(text) is None:
        return False
    if any(ch in text for ch in "@/\\"):
        return False
    return not text.lower().endswith((".whl", ".zip", ".tar.gz", ".tgz"))


def _dep_lines_plain(agent_dir: Path) -> bool:
    """True when each declared dep of *agent_dir* is a :func:`_plain_dep_line`."""
    lines = list(_pyproject_agent_deps(agent_dir / "pyproject.toml"))
    req = agent_dir / "requirements.txt"
    if req.is_file():
        try:
            text = req.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        lines += agent_site.requirement_lines(text)
    return all(_plain_dep_line(line) for line in lines)


def _gated_install_agent_deps(
    agent_dir: Path,
    settings: Any,
    *,
    agent_name: str,
    local_path: str | None,
) -> None:
    """THE gate of the host install. The ONLY caller of ``_install_agent_deps``.

    Task 3850 (owner decision, 2026-11-22), D85 and D129:

    * A repo that declares no dep loads as before. Nothing installs.
    * A ``local_path`` inside the platform ``apps/agents`` tree
      (:func:`first_party_source`) whose dep files are its own
      (:func:`_dep_files_untouched`) and name only index projects
      (:func:`_dep_lines_plain`) installs as before. The install reads the
      dep files of the source dir, never of the copy (task 4375).
    * Such a source whose dep files changed, or name a file, installs
      nothing. It logs ``loader.agent_deps_skipped`` and still loads, so a
      file that a run wrote into a shared copy cannot stop a built-in agent.
    * Any other source that declares a dep raises :class:`AgentDepsRefused`.
      That includes each GitHub clone, also one of ``github_org``. It
      installs nothing, and the log line names the agent, never a package.

    A clone has no ``local_path``, so the caller passes None, and the clone
    never reaches the installer. Fence: ``tests/unit/test_agent_deps_first_party.py``.
    """
    agent_site.ensure_on_sys_path()
    if not _declares_agent_deps(agent_dir):
        return
    source = "local" if local_path else "github"
    source_dir = first_party_source(local_path)
    if source_dir is not None:
        if not _dep_files_untouched(agent_dir, source_dir=source_dir):
            reason = "dep_files_changed"
        elif not _dep_lines_plain(source_dir):
            reason = "dep_line_names_a_file"
        else:
            # Task 4375: the install reads the dep files of the source, not
            # of the copy. The check above found the same bytes in both. A
            # run can write the copy after that check, and no lock stops it.
            # The deploy owns the source. On the production unit only (BH-2),
            # ProtectSystem=strict makes it read-only to the gateway. The
            # rollback drop-in of BH-2 (acb-gateway-90-bh2-off.conf) sets
            # ProtectSystem=no, and a dev box has no unit. There, the gateway
            # can write the source too (task 4619).
            _install_agent_deps(agent_dir, settings, dep_dir=source_dir)
            return
        _log.warning(
            "loader.agent_deps_skipped", agent=agent_name, source=source, reason=reason,
        )
        return
    _log.warning(
        "loader.agent_deps_refused", agent=agent_name, source=source,
        reason="not_first_party",
    )
    raise AgentDepsRefused(AGENT_DEPS_REFUSED_TEXT.format(agent=agent_name))


def warm_install_agent_deps(
    agent_name: str,
    agent_dir: Path,
    settings: Any,
    *,
    local_path: str | None,
) -> bool:
    """Gateway startup: install the deps of a working copy that is already on disk.

    It goes through :func:`_gated_install_agent_deps`, with the registry's
    ``local_path``. A refusal never stops the gateway. It logs one line that
    names the agent, and it skips that agent. True when the gate passed,
    False when it refused.
    """
    try:
        _gated_install_agent_deps(
            agent_dir, settings, agent_name=agent_name, local_path=local_path,
        )
    except AgentDepsRefused:
        _log.warning("loader.agent_deps_skipped_at_startup", agent=agent_name)
        return False
    return True


def _install_agent_deps(
    agent_dir: Path, settings: Any, *, dep_dir: Path | None = None,
) -> None:
    """Install an agent's (or skill's) declared dependencies into agent-site.

    It reads ``requirements.txt`` and ``pyproject.toml`` from *dep_dir*, and
    with no *dep_dir* from *agent_dir*. The marker and the dep status go to
    *agent_dir*.

    ⚠️ Call :func:`_gated_install_agent_deps`, never this. Only the gate may
    call it, so only a first-party repo installs on the host (task 3850).
    Fence: ``tests/unit/test_agent_deps_first_party.py``.

    Agents are imported into the gateway interpreter and run in-process, so a
    third-party package that an agent or its skills import must be importable
    there. WS-49 BH-7 (BH-D10): the install goes to
    ``/var/lib/acb-gateway/agent-site`` with ``uv pip install --target``, and
    NEVER into the shared venv, because the deploy runs code from the venv as
    a user with sudo. ``agent_site`` builds the command, with ``-c`` and the
    venv's freeze, so a package never takes a version that differs from the
    venv. The gateway appends agent-site to ``sys.path`` after the venv.

    Sources: ``requirements.txt`` (installed verbatim) and the
    ``[project].dependencies`` of ``pyproject.toml`` (platform packages skipped).

    RCE guard (BO-7 fast pass): unless ``settings.agent_deps_allow_source_
    builds`` is explicitly set, installs run with ``--only-binary=:all:`` —
    wheels only. An sdist's ``setup.py``/PEP 517 build backend can run
    arbitrary code at install time, in the gateway's own process, before any
    tool-call permission gate is even relevant; a wheel install is just an
    unzip. This runs BEFORE ``agents.py`` is ever imported, so it is not
    covered by anything downstream in the loader — the wheel-only restriction
    is the actual boundary here, not a defense in depth on top of one.

    A declared dependency that the venv already provides at an allowed
    version (an editable workspace member too) is skipped before any uv call.
    A venv package at a version that the agent does not allow is a conflict:
    it is not installed, and the dep status is red on every load. The marker
    holds the conflict, so a standing conflict runs no uv again.
    When the venv provides all of them, the loader runs no uv.

    Best-effort + idempotent: a SHA-256 of the deps to install, the target dir
    and the constraints is cached in ``.git/acb-deps-hash``, and an unchanged
    set is skipped. The target is in the hash (spec Q3b), so an agent that was
    installed into the venv before BH-7 installs again into agent-site on its
    next load. A failed install logs a warning and never blocks the agent run.
    When the unit's dirs are absent (``agent_site.not_ready``), the loader
    logs that it skipped the install, and it never falls back to the venv.
    On the ``local_path`` path no lock holds the working copy while this
    runs, so a run can write the copy after the gate read it. So the gate
    passes the first-party source as *dep_dir*, and this reads no dep file
    of the copy (task 4375). The source is read-only to the gateway only on
    the production unit, where BH-2 sets ``ProtectSystem=strict``. The BH-2
    rollback drop-in (``acb-gateway-90-bh2-off.conf``) sets
    ``ProtectSystem=no``, and a dev box has no unit (task 4619).
    """
    import hashlib  # noqa: PLC0415

    agent_site.ensure_on_sys_path()
    src = agent_dir if dep_dir is None else dep_dir
    try:
        req = src / "requirements.txt"
        pyproject = src / "pyproject.toml"
        sources: list[str] = []
        pyproject_deps: list[str] = []

        if req.is_file():
            sources.append(req.read_text(encoding="utf-8", errors="replace"))
        if pyproject.is_file():
            pyproject_deps = _pyproject_agent_deps(pyproject)
            sources.append("\n".join(pyproject_deps))

        if not req.is_file() and not pyproject_deps:
            return  # nothing declared to install

        # WS-49 BH-7 fix rounds 1 and 2. --target does not see the venv, so a
        # dependency that the venv already holds would resolve on PyPI. An
        # editable workspace member (skill-projects) answers 404 there. So
        # classify() sorts each line first. A line the venv provides at an
        # allowed version, or whose marker is false here, is not installed.
        # A line that asks for a venv package at a version the venv does not
        # hold is a CONFLICT. It is not installed either, because a second
        # copy would shadow the venv in a child. The rest of the deps install
        # as normal, the dep status is red and names the conflict, and no
        # marker is written. That is how a failed install already reports.
        req_v = agent_site.classify(
            agent_site.requirement_lines(sources[0]) if req.is_file() else []
        )
        py_v = agent_site.classify(pyproject_deps)
        provided = req_v.provided + py_v.provided
        conflicts = req_v.conflicts + py_v.conflicts
        if provided:
            _log.info(
                "loader.deps_provided_by_venv", agent=agent_dir.name,
                deps=[f"{spec} ({version})" for spec, version in provided],
            )
        if req_v.not_here or py_v.not_here:
            _log.info(
                "loader.deps_marker_false", agent=agent_dir.name,
                deps=req_v.not_here + py_v.not_here,
            )
        if conflicts:
            _log.warning("loader.deps_conflict", agent=agent_dir.name, conflicts=conflicts)
        conflict_text = "\n".join(f"conflict: {c}" for c in conflicts)
        marker = agent_dir / ".git" / "acb-deps-hash"
        if not req_v.to_install and not py_v.to_install:
            if conflicts:
                _write_dep_status(
                    agent_dir, ok=False, error=conflict_text, needs_system=[],
                    has_requirements=req.is_file(), pyproject_dep_count=len(pyproject_deps),
                )
                return  # nothing to install, and no marker
            # The venv provides every declared dependency: no uv at all. The
            # marker holds the venv versions, so a warm load that finds the
            # same set returns here at once.
            digest = hashlib.sha256(
                "\x00".join([
                    "venv-provides-all",
                    *(f"{spec}={version}" for spec, version in provided),
                    *req_v.not_here, *py_v.not_here,
                    f"target={agent_site.AGENT_SITE}",
                ]).encode("utf-8", "replace")
            ).hexdigest()
            try:
                if marker.is_file() and marker.read_text(encoding="utf-8").strip() == digest:
                    return  # unchanged since the last check
            except Exception:  # noqa: BLE001
                pass
            _write_dep_status(
                agent_dir, ok=True, error="", needs_system=[],
                has_requirements=req.is_file(), pyproject_dep_count=len(pyproject_deps),
            )
            try:
                marker.write_text(digest, encoding="utf-8")
            except Exception:  # noqa: BLE001
                pass
            return

        reason = agent_site.not_ready()
        uv = agent_site.find_uv()
        if reason is None and not uv:
            reason = "uv is not on this box"
        if reason is not None or uv is None:
            _log.warning(
                "loader.deps_install_skipped", agent=agent_dir.name, error=reason,
            )
            _write_dep_status(
                agent_dir, ok=False, error=f"install skipped: {reason}",
                needs_system=[], has_requirements=req.is_file(),
                pyproject_dep_count=len(pyproject_deps),
            )
            return
        constraints = agent_site.prepare(uv)

        # The hash holds the set to install, each conflict with its venv
        # version, the target (spec Q3b) and the constraints digest. So a new
        # venv state installs again, and a conflict added or resolved later
        # changes the hash too. Fences: test_agent_deps_target.py (the hash
        # tests).
        digest = hashlib.sha256(
            "\x00".join([
                *req_v.to_install,
                "--",
                *py_v.to_install,
                "--",
                *conflicts,
                f"target={agent_site.AGENT_SITE}",
                f"constraints={constraints}",
            ]).encode("utf-8", "replace")
        ).hexdigest()
        try:
            if marker.is_file() and marker.read_text(encoding="utf-8").strip() == digest:
                # Unchanged since the last good install: no uv (fix round 3,
                # P2-d). A standing conflict still reports red on each load.
                if conflicts:
                    _write_dep_status(
                        agent_dir, ok=False, error=conflict_text, needs_system=[],
                        has_requirements=req.is_file(),
                        pyproject_dep_count=len(pyproject_deps),
                    )
                return
        except Exception:  # noqa: BLE001
            pass

        only_binary = not bool(getattr(settings, "agent_deps_allow_source_builds", False))
        args: list[str] = []
        if req_v.to_install and not req_v.dropped:
            # Nothing dropped: the agent's OWN file, so its relative includes
            # and its hash lines resolve as the author wrote them.
            args += ["-r", str(req)]
        elif req_v.to_install:
            # Some lines dropped: the rest go to a file of the gateway's own.
            # Each -r/-c include is made absolute against the agent dir, and
            # each kept pin carries its own --hash options on its line.
            req_dir = agent_site.CACHE_ROOT / "requirements"
            req_dir.mkdir(exist_ok=True)
            to_file = req_dir / f"{agent_dir.name}.txt"
            lines = agent_site.absolute_includes(req_v.to_install, src)
            to_file.write_text("\n".join(lines) + "\n", encoding="utf-8")
            args += ["-r", str(to_file)]
        args += py_v.to_install
        cmds = [agent_site.install_command(uv, args, only_binary=only_binary)]

        installed = True
        errors: list[str] = [conflict_text] if conflicts else []
        for cmd in cmds:
            try:
                result = subprocess.run(
                    cmd, capture_output=True, text=True, timeout=600,
                    env=child_env(),
                )
                if result.returncode != 0:
                    installed = False
                    err = (result.stderr or result.stdout or "")
                    errors.append(err)
                    _log.warning(
                        "loader.deps_install_failed",
                        agent=agent_dir.name,
                        tool="uv",
                        error=err[-700:],
                    )
            except Exception as exc:  # noqa: BLE001
                installed = False
                errors.append(str(exc))
                _log.warning(
                    "loader.deps_install_error",
                    agent=agent_dir.name, error=str(exc),
                )
        agent_site.prune_venv_duplicates()
        agent_site.scrub()

        # Persist a machine-readable status so the agents page can surface
        # unmet dependencies (and any apt/system packages the build needs).
        ok = installed and not conflicts
        joined_err = "\n".join(errors)
        needs_system = [] if ok else _detect_system_packages(joined_err)
        _write_dep_status(
            agent_dir,
            ok=ok,
            error="" if ok else joined_err[-1200:],
            needs_system=needs_system,
            has_requirements=req.is_file(),
            pyproject_dep_count=len(pyproject_deps),
        )

        if installed:
            # The marker goes in when uv succeeded, even with a conflict, so
            # the next load runs no uv. The conflict is in the digest.
            try:
                marker.write_text(digest, encoding="utf-8")
            except Exception:  # noqa: BLE001
                pass
        if ok:
            _log.info(
                "loader.deps_installed",
                agent=agent_dir.name,
                requirements=req.is_file(),
                pyproject_deps=len(pyproject_deps),
                target=str(agent_site.AGENT_SITE),
            )
        else:
            _log.warning(
                "loader.deps_unmet",
                agent=agent_dir.name, needs_system=needs_system,
            )
    except Exception as exc:  # noqa: BLE001
        _log.warning(
            "loader.deps_install_skipped",
            agent=agent_dir.name, error=str(exc),
        )


# ---------------------------------------------------------------------------
# Module import helpers
# ---------------------------------------------------------------------------

def _import_module_file(
    agent_dir: Path, filename: str, *, module_name: str, source: str | None = None
) -> Any:
    """Load *filename* from *agent_dir* as an isolated Python module named *module_name*.

    With *source*, run that text in place of the file's bytes. ``__file__``
    still names the file, so a wrapper finds its scripts beside it. The
    compile takes no future flag from this module (``dont_inherit``), as the
    importer does.
    """
    module_file = agent_dir / filename
    if not module_file.exists():
        raise AgentLoadError(f"No {filename} found in {agent_dir}")

    spec = importlib.util.spec_from_file_location(module_name, module_file)
    if spec is None or spec.loader is None:
        raise AgentLoadError(f"importlib could not build a spec for {module_file}")

    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module  # register so relative imports inside the file work
    try:
        if source is None:
            spec.loader.exec_module(module)  # type: ignore[union-attr]
        else:
            exec(_compiled(source, str(module_file)), module.__dict__)
    except Exception as exc:
        del sys.modules[module_name]
        raise AgentLoadError(
            f"{filename} exec failed for module {module_name!r}: {exc}"
        ) from exc

    return module


def _import_graph_module(agent_dir: Path, *, module_name: str) -> Any:
    """Load ``graph.py`` from *agent_dir* (deprecated — prefer _import_module_file)."""
    return _import_module_file(agent_dir, "graph.py", module_name=module_name)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

class LoadedAgent:
    """Holds a successfully loaded agent for the duration of a single run.

    Use as a context manager::

        with load_agent("task-manager", run_id=run_id) as agent:
            graph = agent.build_graph()
            ...
        # sys.path entries removed, module unregistered.
        # The local clone on disk is preserved for the next event.

    Attributes:
        agent_name:  Bare agent name, e.g. ``"task-manager"``.
        run_id:      Unique execution ID.
        agent_dir:   Path to the local clone of ``agent-{agent_name}``.
                     Pass this to Self_Mutation_Node so it can push PRs
                     directly from the existing authenticated clone.
        config:      Parsed ``config.json`` dict (empty dict if absent/unparseable).
    """

    def __init__(
        self,
        agent_name: str,
        run_id: str,
        agent_dir: Path,
        graph_module: Any,
        injected_paths: list[str],
        module_name: str,
        config: dict[str, Any] | None = None,
    ) -> None:
        self.agent_name = agent_name
        self.run_id = run_id
        self.agent_dir = agent_dir  # exposed so mutation.py can push from here
        self.config: dict[str, Any] = config or {}
        self._graph_module = graph_module
        self._injected_paths = injected_paths
        self._module_name = module_name

    def build_agents(self) -> list[Any]:
        """Load ``agents.py`` and return its ``build_agents()`` result (MAF convention).

        Agent repos **must** export ``build_agents() -> list[Agent]`` in ``agents.py``.
        See ``_templates/agent-template/agents.py`` for the required structure.

        Raises:
            :class:`AgentLoadError` if ``agents.py`` is missing or does not export
            ``build_agents``.
        """
        agents_file = self.agent_dir / "agents.py"
        if not agents_file.exists():
            graph_file = self.agent_dir / "graph.py"
            if graph_file.exists():
                raise AgentLoadError(
                    f"Agent {self.agent_name!r} has graph.py but not agents.py. "
                    "This is a LangGraph-style agent that needs to be migrated. "
                    "Add agents.py exporting build_agents() -> list[Agent] using MAF. "
                    "See _templates/agent-template/agents.py for the required structure."
                )
            raise AgentLoadError(
                f"Agent {self.agent_name!r}: no agents.py found in {self.agent_dir}. "
                "Agent repos must export build_agents() -> list[Agent] in agents.py."
            )

        module_name = f"_agent_{self.run_id.replace('-', '_')}_agents"
        agents_module = _import_module_file(
            self.agent_dir, "agents.py", module_name=module_name,
            source=_safe_agents_source(self.agent_name, agents_file),
        )
        if not hasattr(agents_module, "build_agents"):
            raise AgentLoadError(
                f"Agent {self.agent_name!r}: agents.py must export a "
                "`build_agents()` function returning a list of MAF agents."
            )
        result = agents_module.build_agents()
        if not isinstance(result, list):
            raise AgentLoadError(
                f"Agent {self.agent_name!r}: build_agents() must return a list, "
                f"got {type(result).__name__}."
            )
        # WS-43n: a Copilot SDK agent still runs until WS-43r, with one
        # deprecation line. After WS-43r it does not load.
        _check_built_runtime(self.agent_name, result)
        return result

    def build_graph(self) -> Any:
        """Deprecated — load ``graph.py`` and return its StateGraph.

        New agent repos should use ``build_agents()`` instead.
        """
        if self._graph_module is None:
            raise AgentLoadError(
                f"Agent {self.agent_name!r}: no graph.py (MAF agent — use build_agents() instead)."
            )
        if not hasattr(self._graph_module, "build_graph"):
            raise AgentLoadError(
                f"Agent {self.agent_name!r}: graph.py must export a "
                "`build_graph()` function returning a StateGraph."
            )
        return self._graph_module.build_graph()

    def cleanup(self) -> None:
        """Remove injected sys.path entries and unregister the run module.

        Does NOT delete the local clone — it is reused by future events.
        """
        sys.modules.pop(self._module_name, None)
        for p in self._injected_paths:
            try:
                sys.path.remove(p)
            except ValueError:
                pass

    def __enter__(self) -> "LoadedAgent":
        return self

    def __exit__(self, *_: object) -> None:
        self.cleanup()


def _attach_skill_repos(
    skill_repos: list[str],
    *,
    agent_name: str,
    org: str,
    token: str | None,
    cache_root: Path,
    settings: Any,
) -> list[str]:
    """Make each skill of ``config.json`` importable. Return the paths it put
    on ``sys.path``.

    A skill that the gateway's venv already provides (a workspace member such
    as ``skill-projects`` or ``skill-my-tasks``) is used from the venv. The
    loader does not clone it, and it puts no path before the venv. A clone of
    ``{org}/{skill}`` would only shadow the monorepo's copy with an older
    one, and with no valid token every load logged a failed clone
    (production, 2026-10-18).

    Any other skill is cloned or pulled as before: a skill of a repo agent
    that the venv does not hold still needs its repo. A failed clone logs a
    warning and the agent still loads.
    Fence: ``tests/unit/test_loader_venv_skills.py``.
    """
    injected: list[str] = []
    for skill_repo_name in skill_repos:
        provided = agent_site.venv_version(skill_repo_name)
        if provided is not None:
            _log.info(
                "loader.skill_provided_by_venv",
                skill=skill_repo_name, agent=agent_name, version=provided,
            )
            continue
        try:
            skill_dir = _ensure_repo(
                skill_repo_name,
                org=org,
                token=token,
                cache_root=cache_root,
                settings=settings,
            )
        except Exception as exc:  # noqa: BLE001
            _log.warning(
                "loader.skill_clone_failed",
                skill=skill_repo_name,
                agent=agent_name,
                error=str(exc),
            )
            continue
        skill_src = skill_dir / "src"
        skill_path = str(skill_src if skill_src.exists() else skill_dir)
        sys.path.insert(0, skill_path)
        injected.append(skill_path)
    return injected


def load_agent(
    agent_name: str,
    *,
    run_id: str | None = None,
    repo_name: str | None = None,
    local_path: str | None = None,
) -> LoadedAgent:
    """Ensure the agent repo is up-to-date locally, then import its graph.

    On first call:  full ``git clone`` (~5–20 s depending on repo size).
    On subsequent calls:  ``git pull --ff-only`` (< 0.5 s typically).

    Args:
        agent_name: Bare agent name, e.g. ``"task-manager"``.
                    The repo resolved will be ``{github_org}/agent-{agent_name}``
                    unless *repo_name* overrides it.
        run_id:     Unique ID for this execution (auto-generated if ``None``).
                    Used only for the Python module name — the filesystem path
                    is *not* namespaced by run_id (it is shared across runs).
        repo_name:  Optional override for the GitHub repository name.
                    Use when the repo is not named ``agent-{agent_name}``
                    (e.g. ``repo_name="sales-prospector"`` for a repo that
                    lives at ``FracktalWorks/sales-prospector``).
        local_path: Absolute path to a local agent directory.  When supplied,
                    no git clone is performed — the directory is used as-is.
                    Takes priority over *repo_name*.  Useful during development
                    when the agent lives at e.g.
                    ``C:/Users/dev/Github/sales-prospector``.

    Returns:
        A :class:`LoadedAgent` context manager.

    Raises:
        :class:`AgentLoadError` if clone/pull or import fails.
    """
    settings = get_settings()
    run_id = run_id or str(uuid.uuid4())

    org: str = getattr(settings, "github_org", "FracktalWorks")
    token: str | None = _get_auth_token(settings)
    cache_root = Path(getattr(settings, "agents_clone_dir", "/tmp/acb_agents")) / "repos"

    # ── Local-path with local git tracking ──────────────────────────────────
    # When a local_path is registered (e.g. during local development) we copy
    # the source into the persistent cache and auto-initialise a local-only git
    # repo.  This gives pure MAF agents the same version-control benefits as
    # GitHub-sourced agents: commit tracking, mutation sandbox compatibility,
    # and rollback via git reset.
    if local_path:
        source_dir = Path(local_path)
        if not source_dir.is_dir():
            raise AgentLoadError(
                f"local_path {local_path!r} does not exist or is not a directory."
            )

        # Use the cache directory as the working copy — isolates the running
        # agent from the development source and gives the mutation sandbox a
        # clean, git-tracked directory to mount.
        agent_dir = cache_root / agent_name
        _ensure_local_git_repo(source_dir, agent_dir, settings)
        # Task 3850: only a source inside the platform's apps/agents installs.
        _gated_install_agent_deps(
            agent_dir, settings, agent_name=agent_name, local_path=local_path,
        )

        config_path = agent_dir / "config.json"
        config: dict[str, Any] = {}
        skill_repos: list[str] = []
        if config_path.exists():
            try:
                config = json.loads(config_path.read_text(encoding="utf-8", errors="replace"))
                skill_repos = config.get("skill_repos", [])
            except Exception as exc:  # noqa: BLE001
                _log.warning("loader.config_parse_error", agent=agent_name, error=str(exc))

        injected_paths = _attach_skill_repos(
            skill_repos, agent_name=agent_name, org=org, token=token,
            cache_root=cache_root, settings=settings,
        )

        agent_path = str(agent_dir)
        sys.path.insert(0, agent_path)
        injected_paths.append(agent_path)

        module_name = f"_agent_{run_id.replace('-', '_')}_graph"
        if (agent_dir / "agents.py").exists():
            graph_module: Any = None
        else:
            graph_module = _import_graph_module(agent_dir, module_name=module_name)
        _log.info("loader.agent_ready_local", agent=agent_name, run_id=run_id, path=str(agent_dir))
        return LoadedAgent(
            agent_name=agent_name,
            run_id=run_id,
            agent_dir=agent_dir,
            graph_module=graph_module,
            injected_paths=injected_paths,
            module_name=module_name,
            config=config,
        )

    # ── GitHub clone path ───────────────────────────────────────────────────

    # Resolve the GitHub repo name.
    # Priority: explicit kwarg → default "agent-{name}"
    # When repo_name contains "/" it is an "org/repo" slug — extract the org
    # so agents from external GitHub orgs (e.g. vjvarada/agent-startup-guru)
    # are cloned from the correct org instead of the default github_org.
    agent_repo = repo_name or f"agent-{agent_name}"
    if repo_name and "/" in repo_name:
        org, agent_repo = repo_name.split("/", 1)
    agent_dir = _ensure_repo(
        agent_repo,
        org=org,
        token=token,
        cache_root=cache_root,
        settings=settings,
        clone_as=agent_name,  # always cache under the logical agent name
    )

    # Read config.json → discover skill repos, declared integrations, and optional
    # repo_name override (allows repos not named "agent-{name}" to be loaded).
    config_path = agent_dir / "config.json"
    config: dict[str, Any] = {}
    skill_repos: list[str] = []
    if config_path.exists():
        try:
            config = json.loads(config_path.read_text(encoding="utf-8", errors="replace"))
            skill_repos = config.get("skill_repos", [])
        except Exception as exc:  # noqa: BLE001
            _log.warning("loader.config_parse_error", agent=agent_name, error=str(exc))

    # Ensure each skill repo is present and up-to-date
    injected_paths = _attach_skill_repos(
        skill_repos, agent_name=agent_name, org=org, token=token,
        cache_root=cache_root, settings=settings,
    )

    # Inject agent repo path
    agent_path = str(agent_dir)
    sys.path.insert(0, agent_path)
    injected_paths.append(agent_path)

    # Import graph.py with a unique module name per run_id
    # (concurrent runs of the same agent each get their own Python module object)
    # MAF agents use agents.py (not graph.py) — skip the graph import if agents.py exists.
    # The repo may contain both files (old graph.py + new agents.py during migration);
    # agents.py always wins when present.
    module_name = f"_agent_{run_id.replace('-', '_')}_graph"
    agents_file = agent_dir / "agents.py"
    if agents_file.exists():
        # MAF agent repo — graph_module is unused; build_agents() handles import.
        graph_module: Any = None
    else:
        graph_module = _import_graph_module(agent_dir, module_name=module_name)

    _log.info(
        "loader.agent_ready",
        agent=agent_name,
        run_id=run_id,
        skills=skill_repos,
        agent_dir=str(agent_dir),
    )

    return LoadedAgent(
        agent_name=agent_name,
        run_id=run_id,
        agent_dir=agent_dir,
        graph_module=graph_module,
        injected_paths=injected_paths,
        module_name=module_name,
        config=config,
    )


# ---------------------------------------------------------------------------
# Auth token resolution — swap body of _get_auth_token() to enable GitHub App
# ---------------------------------------------------------------------------

def _get_auth_token(settings: Any) -> str | None:
    """Resolve the best available auth token for GitHub operations.

    Current strategy: PAT from ``GITHUB_TOKEN`` env var.

    Upgrade path — GitHub App (short-lived, scoped tokens):
      1. Set ``GITHUB_APP_ID``, ``GITHUB_APP_PRIVATE_KEY_PATH``,
         ``GITHUB_INSTALLATION_ID`` in .env.
      2. Replace the body of this function with::

             return _get_github_app_token(settings)

      where ``_get_github_app_token`` generates a JWT, exchanges it for an
      installation access token via the GitHub Apps API, and caches the token
      until it expires (tokens are valid for 1 hour).
    """
    return getattr(settings, "github_token", None) or None
