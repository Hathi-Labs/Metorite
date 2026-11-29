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
import itertools
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from typing import Any

from acb_common import get_logger, get_settings
from acb_common import git_credentials as git_auth
from acb_common.child_env import child_env

from acb_skills import agent_site

_log = get_logger("acb_skills.loader")


class AgentLoadError(Exception):
    """Raised when an agent or skill repo cannot be cloned or imported."""


# ---------------------------------------------------------------------------
# The Copilot SDK runtime is leaving (D84, D92, WS-43n)
# ``project-docs/specs/maf_coding_engine.md`` §15.5 is the design.
# ---------------------------------------------------------------------------

#: The text that a refused Copilot agent gets, at registration (HTTP 400 in
#: ``gateway/routes/agent.py``) and at load time (``AgentRuntimeUnsupported``).
#: One text, so the two refusals cannot tell a repo owner two things.
COPILOT_MIGRATION_TEXT = (
    "Metorite no longer runs GitHub Copilot SDK agents (D84, D92). "
    "Change the repo so that agents.py build_agents() returns an "
    "agent_framework.Agent, and set \"runtime\": \"maf\" in config.json "
    "(or remove the field, because \"maf\" is the default). "
    "See project-docs/specs/maf_coding_engine.md section 15.5."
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
    "It runs on the GitHub Copilot SDK runtime, which Metorite retired "
    "(D84, D92), so it does not run as a specialist. Use another registered "
    "agent, or answer with your own tools."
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
            "#!/bin/sh\n"
            "echo 'Direct push blocked: commits are queued for human approval'\n"
            "echo 'Approve via the Metorite Control Plane inbox.'\n"
            "exit 1\n",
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
# Before WS-49 BH-1 the wrapper template in ``_sync_new_skills`` gave the
# script the whole gateway env. A clone keeps such a wrapper until it changes.
# So each load upgrades it on disk, and the import upgrades or refuses it in
# memory. Both read the code through ``ast``. A new layout, a comment or a
# person's edit does not hide a wrapper.
#
# A function is "generated" when it is at the top level of ``agents.py`` and
# it holds an import that binds ``asyncio as _a``. Every version of the
# template writes that alias. The signature, the docstring and the banner
# comment are no proof, because a person may edit each one.
#
# A generated wrapper is safe when each process that it starts gets ``env=``
# from ``child_env``. The check fails closed. An old wrapper that the upgrade
# cannot make safe stays on disk as it is, because a person may have edited
# it. At the import its body raises ``WRAPPER_REFUSED_TEXT``, so it starts no
# process.

_WrapperFn = ast.AsyncFunctionDef | ast.FunctionDef

#: The docstring that every version of the template writes. It names the skill.
_WRAPPER_DOC = re.compile(r"\ARun (?P<stem>.+) \((?P<skill>.+)\)\. Pass CLI args as strings\.\Z")
_CHILD_ENV_IMPORT = "from acb_common.child_env import child_env as _child_env"
#: The line breaks of the Python tokenizer. ``ast`` counts lines by these.
_LINE_BREAK = re.compile(r"\r\n|\r|\n")
#: A call to one of these names starts a process. So does a call that takes
#: one as an argument, such as ``to_thread(_s.run, ...)``. Each one must pass
#: ``env=`` from ``child_env``. A spawn that takes no ``env=`` is never safe.
_SPAWN_NAMES = frozenset({
    "run", "Popen", "call", "check_call", "check_output", "getoutput",
    "getstatusoutput", "system", "popen", "startfile",
    "create_subprocess_exec", "create_subprocess_shell",
    "posix_spawn", "posix_spawnp",
    "execl", "execle", "execlp", "execlpe", "execv", "execve", "execvp", "execvpe",
    "spawnl", "spawnle", "spawnlp", "spawnlpe", "spawnv", "spawnve", "spawnvp", "spawnvpe",
})
#: The names that reach the whole env.
_WHOLE_ENV_NAMES = frozenset({"environ", "environb"})

#: What a refused tool says when the model calls it.
WRAPPER_REFUSED_TEXT = (
    "This tool is off. Its wrapper in agents.py passes the whole server "
    "environment to the script, and Metorite could not upgrade it. Edit the "
    "wrapper to use child_env (WS-49 BH-1)."
)


def _binds_alias(node: ast.AST) -> bool:
    return isinstance(node, ast.Import) and any(
        a.name == "asyncio" and a.asname == "_a" for a in node.names
    )


#: The module-level blocks that a person can put a wrapper in.
_MODULE_BLOCKS = (ast.If, ast.Try, ast.TryStar, ast.With, ast.AsyncWith,
                  ast.For, ast.AsyncFor, ast.While)


def _module_functions(stmts: list[ast.stmt]) -> list[_WrapperFn]:
    """The functions at module level, in the order of the text. The walk
    goes into an ``if``, ``try``, ``with`` or loop block, and never into a
    class or a function."""
    out: list[_WrapperFn] = []
    for stmt in stmts:
        if isinstance(stmt, ast.AsyncFunctionDef | ast.FunctionDef):
            out.append(stmt)
        elif isinstance(stmt, _MODULE_BLOCKS):
            for field in ("body", "orelse", "finalbody"):
                out.extend(_module_functions(getattr(stmt, field, [])))
            for handler in getattr(stmt, "handlers", []):
                out.extend(_module_functions(handler.body))
    return out


def _generated_wrappers(tree: ast.AST) -> list[tuple[_WrapperFn, str, ast.stmt]]:
    """Return each generated wrapper at the module level of *tree*.

    Each item is ``(function, skill, first statement after the docstring)``.
    The skill is ``"?"`` when a person edited the docstring.
    """
    found: list[tuple[_WrapperFn, str, ast.stmt]] = []
    for node in _module_functions(getattr(tree, "body", [])):
        if not any(_binds_alias(sub) for sub in ast.walk(node)):
            continue
        doc = ast.get_docstring(node, clean=False)
        body = node.body[1:] if doc is not None else node.body
        if not body:
            continue
        match = _WRAPPER_DOC.match(doc or "")
        found.append((node, match.group("skill") if match else "?", body[0]))
    return found


def _is_str(node: ast.AST | None) -> bool:
    return isinstance(node, ast.Constant) and type(node.value) is str


def _is_child_env_call(node: ast.AST) -> bool:
    """True for ``_child_env()`` or ``_child_env(extra={<str>: <str>, ...})``."""
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
            and node.func.id == "_child_env" and not node.args):
        return False
    for kw in node.keywords:
        if kw.arg != "extra" or not isinstance(kw.value, ast.Dict):
            return False
        for key, value in zip(kw.value.keys, kw.value.values, strict=True):
            if not (_is_str(key) and _is_str(value)):
                return False
    return True


def _ref_name(node: ast.AST) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    return None


def _is_whole_env(node: ast.AST) -> bool:
    return _ref_name(node) in _WHOLE_ENV_NAMES


def _is_spawn(call: ast.Call) -> bool:
    """True when *call* starts a process, or hands a spawn to a helper."""
    parts = [call.func, *call.args]
    return any(_ref_name(p) in _SPAWN_NAMES for p in parts) or any(
        isinstance(p, ast.Attribute) and isinstance(p.value, ast.Name) and p.value.id == "_s"
        for p in parts
    )


def _wrapper_is_safe(fn: _WrapperFn) -> bool:
    """True when every spawn of the wrapper passes the ``child_env`` env.

    The check fails closed. It refuses any ``environ`` reference, an ``_env``
    that is not a ``_child_env(...)`` call, a ``_child_env`` that is not the
    seam's, and a spawn with no ``env=`` from the helper.
    """
    if any(a.arg in {"_env", "_child_env"} for a in ast.walk(fn.args) if isinstance(a, ast.arg)):
        return False
    count = {"spawn": 0, "env_store": 0, "env_ok": 0, "env_use": 0, "seam_import": 0}
    for node in ast.walk(fn):
        verdict = _node_verdict(node)
        if verdict == "bad":
            return False
        if verdict == "spawn_env":
            count["spawn"] += 1
            count["env_use"] += 1
        elif verdict == "env_use_only":
            count["env_use"] += 1
        elif verdict is not None:
            count[verdict] += 1
    if count["env_store"] != count["env_ok"] or not count["seam_import"]:
        return False
    if count["env_use"] and not count["env_ok"]:
        return False
    return count["spawn"] > 0


def _node_verdict(node: ast.AST) -> str | None:
    """What one node of a wrapper means for ``_wrapper_is_safe``.

    ``"bad"`` refuses the wrapper. ``None`` means nothing. Each other value
    names a count.
    """
    if isinstance(node, ast.Name):
        if node.id in _WHOLE_ENV_NAMES or node.id == "subprocess":
            return "bad"
        if isinstance(node.ctx, ast.Store | ast.Del):
            if node.id == "_child_env":
                return "bad"
            return "env_store" if node.id == "_env" else None
        return None
    if isinstance(node, ast.Attribute):
        return "bad" if node.attr in _WHOLE_ENV_NAMES else None
    if isinstance(node, ast.Import | ast.ImportFrom):
        return _seam_import_verdict(node)
    if isinstance(node, ast.Assign):
        is_env = (len(node.targets) == 1 and isinstance(node.targets[0], ast.Name)
                  and node.targets[0].id == "_env")
        return "env_ok" if is_env and _is_child_env_call(node.value) else None
    if isinstance(node, ast.Call):
        return _call_verdict(node)
    return None


def _seam_import_verdict(node: ast.Import | ast.ImportFrom) -> str | None:
    """``"bad"`` for an import that binds ``_child_env`` to anything but the seam."""
    verdict = None
    for alias in node.names:
        if (alias.asname or alias.name) != "_child_env":
            continue
        if not (isinstance(node, ast.ImportFrom) and node.module == "acb_common.child_env"
                and alias.name == "child_env" and node.level == 0):
            return "bad"
        verdict = "seam_import"
    return verdict


def _call_verdict(call: ast.Call) -> str | None:
    """``"bad"`` for a spawn with no safe ``env=``, or for any unsafe ``env=``."""
    env = next((kw.value for kw in call.keywords if kw.arg == "env"), None)
    if env is None:
        return "bad" if _is_spawn(call) else None
    uses_env = isinstance(env, ast.Name) and env.id == "_env"
    if not uses_env and not _is_child_env_call(env):
        return "bad"
    if _is_spawn(call):
        return "spawn_env" if uses_env else "spawn"
    return "env_use_only" if uses_env else None


class _Source:
    """Map an ``ast`` position (a line, and a column in UTF-8 bytes) to an
    index in the text."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.starts = [0, *(m.end() for m in _LINE_BREAK.finditer(text))]

    def line_start(self, lineno: int) -> int:
        return self.starts[lineno - 1]

    def line_end(self, lineno: int) -> int:
        """The index after the line break of *lineno*."""
        return self.starts[lineno] if lineno < len(self.starts) else len(self.text)

    def index(self, lineno: int, col: int) -> int:
        begin = self.line_start(lineno)
        line = self.text[begin: self.line_end(lineno)]
        return begin + len(line.encode("utf-8")[:col].decode("utf-8"))

    def start(self, node: ast.AST) -> int:
        return self.index(node.lineno, node.col_offset)  # type: ignore[attr-defined]

    def end(self, node: ast.AST) -> int:
        return self.index(node.end_lineno, node.end_col_offset)  # type: ignore[attr-defined]

    def segment(self, node: ast.AST) -> str:
        return self.text[self.start(node): self.end(node)]

    def newline(self, lineno: int) -> str:
        """The line break at the end of *lineno*, or LF on the last line."""
        found = _LINE_BREAK.search(self.text, self.line_start(lineno))
        return found.group(0) if found else "\n"


def _child_env_for(src: _Source, value: ast.Dict) -> str | None:
    """``_child_env(...)`` for ``{**<env>.environ, <str>: <str>, ...}``."""
    pairs: list[str] = []
    unpacks = 0
    for key, item in zip(value.keys, value.values, strict=True):
        if key is None:
            if not _is_whole_env(item):
                return None
            unpacks += 1
        elif _is_str(key) and _is_str(item):
            pairs.append(f"{src.segment(key)}: {src.segment(item)}")
        else:
            return None
    if unpacks != 1:
        return None
    return f"_child_env(extra={{{', '.join(pairs)}}})" if pairs else "_child_env()"


def _upgrade_edits(src: _Source, fn: _WrapperFn) -> list[tuple[int, int, str]] | None:
    """The edits that give *fn* the ``child_env`` env. ``None`` when no known
    shape fits. Each edit is ``(begin, end, new text)`` in the whole text.

    Shape A: ``_env = {**_os.environ, <extra>}`` becomes ``_child_env(...)``.
    Shape B: a spawn with no ``env=`` takes ``env=_child_env()``. A spawn
    with ``env=<x>.environ`` takes ``_child_env()`` too. The seam import goes
    before the first statement that changed.
    """
    edits: list[tuple[int, int, str]] = []
    anchor: ast.stmt | None = None
    for stmt in fn.body:
        before = len(edits)
        for node in ast.walk(stmt):
            if (isinstance(node, ast.Assign) and len(node.targets) == 1
                    and isinstance(node.targets[0], ast.Name) and node.targets[0].id == "_env"
                    and isinstance(node.value, ast.Dict)):
                new = _child_env_for(src, node.value)
                if new is None:
                    return None
                edits.append((src.start(node.value), src.end(node.value), new))
            elif isinstance(node, ast.Call) and _is_spawn(node):
                env = next((kw for kw in node.keywords if kw.arg == "env"), None)
                if env is not None:
                    if _is_whole_env(env.value):
                        edits.append((src.start(env.value), src.end(env.value), "_child_env()"))
                    continue
                parts: list[ast.AST] = [*node.args, *(kw.value for kw in node.keywords)]
                if not parts or any(kw.arg is None for kw in node.keywords):
                    return None
                last = max(parts, key=lambda p: (p.end_lineno, p.end_col_offset))  # type: ignore[attr-defined]
                at = src.end(last)
                edits.append((at, at, ", env=_child_env()"))
        if anchor is None and len(edits) > before:
            anchor = stmt
    if anchor is None:
        return None
    at = src.line_start(anchor.lineno)
    indent = src.text[at: src.start(anchor)]
    if indent.strip(" \t"):
        return None  # the statement shares its line with other code
    edits.append((at, at, f"{indent}{_CHILD_ENV_IMPORT}{src.newline(anchor.lineno)}"))
    edits.sort(key=lambda e: (e[0], e[1]))
    for (_b1, e1, _n1), (b2, _e2, _n2) in itertools.pairwise(edits):
        if b2 < e1:
            return None
    return edits


def _apply_edits(text: str, edits: list[tuple[int, int, str]], offset: int = 0) -> str:
    for begin, end, new in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        text = text[: begin - offset] + new + text[end - offset:]
    return text


def _refused_segment(segment: str, body_start: int, prefix: str, newline: str) -> str:
    """Keep the def line and the docstring, and make the body raise.

    The body starts at *body_start* in *segment*. *prefix* is the text before
    the first statement on its line: the indent, or a docstring and ``;``.
    """
    return segment[:body_start] + f"{prefix}raise RuntimeError({WRAPPER_REFUSED_TEXT!r}){newline}"


def _parse(text: str) -> ast.Module | None:
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        return None


def upgrade_old_wrappers(
    text: str, *, refuse: bool = False
) -> tuple[str, list[tuple[str, str]], list[tuple[str, str]]]:
    """Upgrade each generated wrapper in *text* that passes the whole env.

    Returns ``(new_text, upgraded, refused)``. Each list holds ``(tool,
    skill)`` pairs. A wrapper that no known shape fits goes to ``refused``.
    By default it stays as it is. With ``refuse=True`` its body becomes a
    ``raise``, for the in-memory import only. Hand-written code and each byte
    outside a changed wrapper stay the same. Text that does not parse comes
    back as it is.
    """
    tree = _parse(text)
    if tree is None:
        return text, [], []
    src = _Source(text)
    upgraded: list[tuple[str, str]] = []
    refused: list[tuple[str, str]] = []
    edits: list[tuple[int, int, str]] = []
    for fn, skill, first in _generated_wrappers(tree):
        if _wrapper_is_safe(fn):
            continue
        begin = src.line_start(fn.lineno)
        end = src.line_end(fn.end_lineno or fn.lineno)
        fn_edits = _upgrade_edits(src, fn)
        if fn_edits is not None:
            # The function alone must parse. An indented one parses in a block.
            segment = _apply_edits(text[begin:end], fn_edits, offset=begin)
            new = _parse("if 1:\n" + segment if fn.col_offset else segment)
            if new is not None and fn.col_offset:
                block = new.body[0] if len(new.body) == 1 else None
                new = ast.Module(body=block.body, type_ignores=[]) if isinstance(block, ast.If) else None
            new_fns = _generated_wrappers(new) if new is not None else []
            if (len(new.body if new else []) == 1 and len(new_fns) == 1
                    and new_fns[0][0].name == fn.name
                    and len(new_fns[0][0].body) == len(fn.body) + 1
                    and _wrapper_is_safe(new_fns[0][0])):
                edits.extend(fn_edits)
                upgraded.append((fn.name, skill))
                continue
        refused.append((fn.name, skill))
        if refuse:
            line = src.line_start(first.lineno)
            stub = _refused_segment(
                text[begin:end], line - begin, text[line: src.start(first)],
                src.newline(first.lineno),
            )
            edits.append((begin, end, stub))
    return _apply_edits(text, edits), upgraded, refused


def _log_wrappers(
    agent: str, upgraded: list[tuple[str, str]], refused: list[tuple[str, str]], *, where: str
) -> None:
    """Write one line for each upgraded or refused wrapper. No env value."""
    for tool, skill in upgraded:
        _log.info("loader.wrapper_env_upgraded", agent=agent, skill=skill, tool=tool, where=where)
    for tool, skill in refused:
        _log.warning(
            "loader.wrapper_refused", agent=agent, skill=skill, tool=tool, where=where,
            hint="A generated wrapper passes the whole env and no known shape fits. "
                 "The tool raises until a person edits it to use child_env.",
        )


def _agents_file_is_clean(agent_dir: Path) -> bool:
    """True when git holds ``agents.py`` with no uncommitted change.

    The upgrade commits the file, and a failed commit restores it with
    ``git checkout``. Both would take a change that nobody committed.
    """
    try:
        status = _run_git(["status", "--porcelain", "--", "agents.py"], cwd=agent_dir, timeout=15)
    except Exception:  # no git means no safe commit
        return False
    return status.returncode == 0 and not status.stdout.strip()


def _replace_atomically(path: Path, data: bytes, temp_dir: Path) -> bool:
    """Write *data* to *path* in one step, with the file's own mode.

    A failure keeps the old bytes and leaves no temp file. *temp_dir* must be
    on the same file system, and outside the work tree.
    """
    import contextlib
    import stat
    import tempfile

    try:
        mode = stat.S_IMODE(path.stat().st_mode)
        fd, tmp = tempfile.mkstemp(prefix=".agents.py.", suffix=".tmp", dir=temp_dir)
    except OSError:
        return False
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except OSError:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        return False
    return True


def _upgrade_agents_file(agent_dir: Path) -> bool:
    """Upgrade the old wrappers in a clone's ``agents.py`` on disk.

    Returns True when the file changed, and the caller commits it. A refused
    wrapper stays on disk as it is, because a person may have edited it.
    ``LoadedAgent.build_agents`` refuses it at the import. The disk stays as
    it is for a link, and for a file with a change that nobody committed. The
    import gate covers both.
    """
    agents_file = agent_dir / "agents.py"
    if agents_file.is_symlink() or not agents_file.is_file():
        return False
    bom = b"\xef\xbb\xbf"
    try:
        raw = agents_file.read_bytes()
        head = bom if raw.startswith(bom) else b""
        text = raw[len(head):].decode("utf-8")
    except (OSError, UnicodeDecodeError):
        return False  # the gate in build_agents still covers it
    new_text, upgraded, refused = upgrade_old_wrappers(text)
    _log_wrappers(agent_dir.name, upgraded, refused, where="clone")
    if new_text == text:
        return False
    if not _agents_file_is_clean(agent_dir):
        _log.warning(
            "loader.wrapper_upgrade_skipped", agent=agent_dir.name, reason="uncommitted_change",
            hint="agents.py holds a change that nobody committed. The import upgrades "
                 "the wrappers in memory.",
        )
        return False
    git_dir = agent_dir / ".git"
    temp_dir = git_dir if git_dir.is_dir() and not git_dir.is_symlink() else agent_dir.parent
    return _replace_atomically(agents_file, head + new_text.encode("utf-8"), temp_dir)


def _safe_agents_source(agent_name: str, agents_file: Path) -> str:
    """The text that ``build_agents`` imports (task 691). It fails closed.

    It reads the file once, with the importer's own decode, and the import
    runs this text. So a change on disk after the check cannot reach the
    import. An old wrapper that a known shape fits is upgraded in memory, and
    any other generated wrapper raises ``WRAPPER_REFUSED_TEXT`` and starts no
    process. The disk upgrade in ``_sync_new_skills`` can miss: the
    local-path load never calls it, a link or a change that nobody committed
    stops it, and a failed commit restores the old file.

    Raises :class:`AgentLoadError` when the file does not read, or when an
    unsafe generated wrapper is still in the text.
    """
    try:
        # The importer's own decode: a BOM and a coding line give the same
        # text here as in the import.
        text = importlib.util.decode_source(agents_file.read_bytes())
    except (OSError, SyntaxError, UnicodeDecodeError, LookupError) as exc:
        raise AgentLoadError(f"Agent {agent_name!r}: agents.py does not read: {exc}") from exc
    new_text, upgraded, refused = upgrade_old_wrappers(text, refuse=True)
    _log_wrappers(agent_name, upgraded, refused, where="import")
    if not (upgraded or refused):
        return text  # each generated wrapper passes the one env already
    tree = _parse(new_text)
    unsafe = (
        ["agents.py"] if tree is None
        else [fn.name for fn, _s, _f in _generated_wrappers(tree) if not _wrapper_is_safe(fn)]
    )
    if unsafe:
        raise AgentLoadError(
            f"Agent {agent_name!r}: the tool wrappers {unsafe} pass the whole env, and "
            "Metorite could not turn them off. Edit them to use child_env (WS-49 BH-1)."
        )
    return new_text


def _sync_new_skills(agent_dir: Path, settings: Any) -> None:
    """Detect scripts in skills/*/scripts/ not yet referenced in agents.py and add wrappers.

    After each git pull, scans the agent repo for Python scripts that don't yet
    appear as tool functions in agents.py.  For each new script, injects an async
    subprocess wrapper and adds it to tools=[...].  Commits and pushes directly to
    the current branch so the update is live on the next run.

    Non-fatal — if agents.py doesn't exist, has no tools=[...], or the push fails,
    the loader continues normally; the sync will be retried on the next pull.
    """
    agents_file = agent_dir / "agents.py"
    if not agents_file.exists():
        return
    if agents_file.is_symlink():
        # Task 691: a link can point outside the clone. Never write through it.
        _log.warning("loader.auto_sync_skipped", agent=agent_dir.name, reason="agents_py_is_a_link")
        return

    # Task 691 (H-281): upgrade each old wrapper first, so the commit below
    # carries the upgrade too.
    upgraded = _upgrade_agents_file(agent_dir)
    current = agents_file.read_text(encoding="utf-8", errors="replace")

    # Discover scripts in skills/*/scripts/ whose stem doesn't appear in agents.py
    new_scripts: list[Path] = []
    for script in sorted(agent_dir.glob("skills/*/scripts/*.py")):
        if script.stem.startswith("_"):
            continue
        if script.stem not in current:
            new_scripts.append(script)

    if not new_scripts:
        if upgraded:
            _commit_agents_file(
                agent_dir, settings,
                "auto-sync: upgrade the old tool wrappers to child_env (WS-49 BH-1)",
                [],
            )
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
        # Unexpected structure: add no tool, but keep an upgrade.
        if upgraded:
            _commit_agents_file(
                agent_dir, settings,
                "auto-sync: upgrade the old tool wrappers to child_env (WS-49 BH-1)",
                [],
            )
        return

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

    names_summary = ", ".join(s.stem for s in new_scripts[:5])
    if len(new_scripts) > 5:
        names_summary += f" (+{len(new_scripts) - 5} more)"
    commit_msg = (
        f"auto-sync: add {len(new_scripts)} new tool(s) to agents.py\n\nAdded: {names_summary}"
    )
    if upgraded:
        commit_msg += "\n\nUpgraded the old tool wrappers to child_env (WS-49 BH-1)."
    _commit_agents_file(agent_dir, settings, commit_msg, tool_names)


def _commit_agents_file(
    agent_dir: Path, settings: Any, commit_msg: str, tool_names: list[str]
) -> None:
    """Commit ``agents.py`` locally. The pending_commit row waits in the inbox."""
    bot_name: str = getattr(settings, "github_bot_name", "metorite-bot")
    bot_email: str = getattr(settings, "github_bot_email", "") or f"{bot_name}@users.noreply.github.com"
    _run_git(["config", "user.name", bot_name], cwd=agent_dir)
    _run_git(["config", "user.email", bot_email], cwd=agent_dir)
    _run_git(["add", "agents.py"], cwd=agent_dir)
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
        _install_agent_deps(clone_dir, settings)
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


def _install_agent_deps(agent_dir: Path, settings: Any) -> None:
    """Install an agent's (or skill's) declared dependencies into agent-site.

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
    Runs under the caller's per-repo lock, so concurrent loads can't race the
    installer.
    """
    import hashlib  # noqa: PLC0415

    agent_site.ensure_on_sys_path()
    try:
        req = agent_dir / "requirements.txt"
        pyproject = agent_dir / "pyproject.toml"
        sources: list[str] = []
        pyproject_deps: list[str] = []

        if req.is_file():
            sources.append(req.read_text(encoding="utf-8", errors="replace"))
        if pyproject.is_file():
            try:
                import tomllib  # noqa: PLC0415
                data = tomllib.loads(
                    pyproject.read_text(encoding="utf-8", errors="replace")
                )
                raw = (data.get("project") or {}).get("dependencies") or []
                pyproject_deps = [
                    d for d in raw
                    if isinstance(d, str) and not _is_platform_dep(d)
                ]
            except Exception:  # noqa: BLE001
                pyproject_deps = []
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
            lines = agent_site.absolute_includes(req_v.to_install, agent_dir)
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
            exec(compile(source, str(module_file), "exec", dont_inherit=True), module.__dict__)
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
        _install_agent_deps(agent_dir, settings)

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
