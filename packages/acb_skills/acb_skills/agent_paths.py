"""Where an agent's code lives, and where each tenant's state lives.

Spec: project-docs/specs/agent_architecture.md §2
      project-docs/specs/memory_architecture.md §5.3

THE PROBLEM THIS SOLVES
-----------------------
``{agents_clone_dir}/repos/{agent}/`` has always been one directory doing two
jobs::

    repos/email-assistant/
        agents.py, config.json, instructions.md   CODE  — versioned, identical
                                                          for every user
        agent-data/, inputs/, outputs/            STATE — mutable, and different
                                                          for every user

Those have opposite lifecycles. Code is replaced wholesale by a ``git pull``;
state must survive one. Code is the same for everyone; state is the thing that
must NOT be. Conflating them is why a personal agent could not get its own
workspace without also forking its source checkout, and why
:func:`acb_memory.blob_store.rehydrate_workspace` restoring into a shared
directory leaks one person's notes in front of the next person's run.

THE SPLIT
---------
::

    code   {agents_clone_dir}/repos/{agent}/            one per agent
    state  {agents_clone_dir}/repos/{agent}/            when instance == ''
           {agents_clone_dir}/state/{agent}/{slug}/     when instance != ''

``instance`` is the key migration 136 added to ``agent_blob``; this module is
the disk agreeing with the database. The vocabulary is the manifest's
(:meth:`acb_skills.manifest.AgentManifest.instance_key`): ``''`` shared,
``u:<email>`` personal, ``t:<team>`` team.

``o:<organization_id>`` is the fourth key (H-201 part 3,
``projects_ai_chat.md`` §21.15). It is the working dir of a SHARED agent for
one tenant. The executor gives it to a run whose manifest key is ``''``, and
it takes the organization from the run binding, never from input. So the code
stays in the one clone, and each tenant's run output, inputs and agent-data
live in a folder of their own. The blob rows of that folder carry the same
key. See :func:`tenant_instance`.

WHY ``instance=''`` RETURNS THE OLD PATH
----------------------------------------
Deliberately, and it is the whole safety argument. Every agent that has not
declared ``sharing.instancing`` resolves to ``''``, so
:func:`agent_state_dir` hands back *byte-identically* the path the loader,
the file browsers and the artifact viewer already use. Those agents cannot
regress, because nothing about them changed. Only an agent that explicitly
declares itself ``personal`` or ``team`` gets a new directory.

That the runtime tolerates "working directory is not the code directory" is
not a hope: ``config.json``'s ``workspace_root`` has always pointed agents at
external repos, and :func:`orchestrator.executor._resolve_effective_agent_dir`
has always honoured it.
"""
from __future__ import annotations

import base64
import enum
import hashlib
import hmac
import re
from pathlib import Path

from acb_skills.memory_tools import run_member_address

__all__ = [
    "AGENT_NAME_RE",
    "BROKER_AGENT_NAMES",
    "KEPT_DIR",
    "KEPT_PREFIX",
    "RUN_DATA_DIR",
    "SKILLS_REL",
    "SKILL_AUTHOR_MARKER",
    "SKILL_AUTHOR_PURPOSE",
    "SKILL_FOREIGN",
    "SKILL_MINE",
    "SKILL_NAME_RULE",
    "SKILL_REFUSAL_TEXT",
    "SKILL_UNCLAIMED",
    "TENANT_INSTANCE_PREFIX",
    "THREAD_HEADS",
    "InvalidAgentName",
    "SkillClaimRefusal",
    "SkillNameRefused",
    "SkillOwnedElsewhere",
    "agent_code_dir",
    "agent_state_dir",
    "claim_skill",
    "clone_root",
    "ensure_state_dir",
    "instance_slug",
    "is_kept_rel",
    "is_loose_rel",
    "is_other_thread_rel",
    "is_personal_instance",
    "is_shared_instance",
    "is_tenant_instance",
    "is_thread_slug",
    "is_valid_agent_name",
    "kept_rel",
    "own_skill_names",
    "refused_write",
    "require_agent_name",
    "run_data_rel",
    "skill_author_id",
    "skill_folder_orphaned",
    "skill_owner",
    "skill_top_rel",
    "state_root",
    "tenant_instance",
    "thread_file_parts",
    "thread_inputs_rel",
    "thread_outputs_rel",
    "thread_scoped_rel",
    "thread_slug",
    "upload_dir_rel",
    "workspace_blob_key",
]

# A state directory records its own partition key. The slug in the path is
# one-way (hash-suffixed), so without this marker nothing could map a
# directory back to the instance its blobs are stored under — and deriving it
# from "whoever is asking" breaks the moment a shared session lets a second
# person open the first person's workspace.
_INSTANCE_MARKER = ".cc-instance"

#: The ONE rule for an agent name that becomes a path segment (H-201 fix
#: round 2). One segment: a letter or digit first, then letters, digits,
#: ``.``, ``_`` or ``-``, at most 64 characters. So ``.``, ``..``, a slash, a
#: NUL and an absolute path can never pass. A name arrives as data from a
#: request, a session row or a registry row, and ``repos/{name}`` must stay
#: inside ``repos/``. Every filesystem use of an agent name goes through
#: :func:`require_agent_name` or :func:`is_valid_agent_name`.
AGENT_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")

#: The agent names that the sandbox broker uses for its own steps (SBX-4b1,
#: ``agent_sandbox.md`` §12.4 decision 11). The broker keys a container by
#: (org, agent, thread), so a registered agent with one of these names would
#: share the container key of a broker step (§6.2). Both names pass
#: :data:`AGENT_NAME_RE`, so ``register_agent`` refuses them by this set.
#: ``user-tool`` is ``USER_TOOL_AGENT`` and ``compute`` is ``COMPUTE_AGENT`` of
#: ``orchestrator/sandbox_broker.py``. Fence:
#: ``tests/unit/test_user_tool_build.py``.
BROKER_AGENT_NAMES: frozenset[str] = frozenset({"user-tool", "compute"})


class InvalidAgentName(ValueError):
    """An agent name that is not one safe path segment."""


def is_valid_agent_name(name: object) -> bool:
    """True when *name* is one safe path segment (:data:`AGENT_NAME_RE`)."""
    return isinstance(name, str) and AGENT_NAME_RE.fullmatch(name) is not None


def require_agent_name(name: object) -> str:
    """*name*, or :class:`InvalidAgentName` when it is not one safe segment."""
    if not is_valid_agent_name(name):
        raise InvalidAgentName(f"not a valid agent name: {str(name)[:80]!r}")
    return str(name)


# Anything outside this set is replaced in a slug. ':' (in ``u:``/``t:``) is
# illegal in Windows filenames and awkward in shell paths everywhere.
_UNSAFE = re.compile(r"[^A-Za-z0-9._-]")

# Keep the readable part short enough that {slug} sits far inside the 255-byte
# filename limit even for a long team name or address. Collisions introduced by
# truncation are resolved by the digest, which is computed over the FULL key.
_SLUG_READABLE_MAX = 48


def _configured_clone_dir() -> Path:
    """The configured clone root, matching every other consumer's fallback."""
    from acb_common import get_settings

    settings = get_settings()
    return Path(
        getattr(settings, "agents_clone_dir", str(Path.home() / ".acb" / "agents"))
    )


def clone_root() -> Path:
    """``{agents_clone_dir}/repos`` — where agent checkouts live."""
    return _configured_clone_dir() / "repos"


def state_root() -> Path:
    """``{agents_clone_dir}/state`` — where per-tenant workspaces live.

    A sibling of ``repos/`` rather than a child, so a ``git clean`` or a
    re-clone inside ``repos/`` can never take a tenant's data with it.
    """
    return _configured_clone_dir() / "state"


def instance_slug(instance: str) -> str:
    """A filesystem-safe, collision-free directory name for an instance key.

    ``"u:alice@fracktal.in"`` → ``"u_alice_fracktal.in-3f2a9c11"``

    Readable enough to debug by ``ls``, and suffixed with a digest of the FULL
    key so two instances can never share a directory — which matters because
    sharing one would be exactly the leak this module exists to prevent.
    Distinct keys that sanitise to the same string (``a+b@x.com`` and
    ``a_b@x.com``) still get distinct directories.
    """
    if not instance:
        return ""
    digest = hashlib.sha256(instance.encode("utf-8")).hexdigest()[:8]
    readable = _UNSAFE.sub("_", instance)[:_SLUG_READABLE_MAX].strip("._-")
    return f"{readable}-{digest}" if readable else digest


#: The prefix of a tenant key. ``o`` for organization, so it can never be read
#: as ``t:<team>``, which is keyed by a team name alone.
TENANT_INSTANCE_PREFIX = "o:"


def tenant_instance(organization_id: object) -> str:
    """``o:<organization_id>``, the key of a shared agent's working dir for one
    tenant (H-201 part 3).

    The caller passes the run's tenant from the run binding (``_RUN_ORG`` or
    ``current_tenant``) or the caller's authenticated identity, never a value
    from a request body. An empty tenant raises ``ValueError``: no tenant means
    no working dir, and the caller must fail closed.
    """
    org = str(organization_id or "").strip()
    if not org:
        raise ValueError("a tenant working dir needs an organization id")
    return f"{TENANT_INSTANCE_PREFIX}{org}"


def is_tenant_instance(instance: object) -> bool:
    """True when *instance* is an ``o:<organization_id>`` key."""
    return (
        isinstance(instance, str)
        and instance.startswith(TENANT_INSTANCE_PREFIX)
        and len(instance) > len(TENANT_INSTANCE_PREFIX)
    )


#: The prefix of a personal key, ``u:<email>`` (``manifest.instance_key``).
PERSONAL_INSTANCE_PREFIX = "u:"
#: The prefix of a team key, ``t:<team>`` (``manifest.instance_key``).
TEAM_INSTANCE_PREFIX = "t:"


def is_personal_instance(instance: object) -> bool:
    """True when *instance* is a ``u:<email>`` key: a dir of one member only."""
    return isinstance(instance, str) and instance.startswith(PERSONAL_INSTANCE_PREFIX)


def is_shared_instance(instance: object) -> bool:
    """True when the dir of *instance* can hold the files of more than one member.

    Every key that is not a personal key (H-245, task 618 review F1): a tenant
    dir (``o:<org>``), a team dir (``t:<team>``), and the shared key ``''``.
    A key that is not a string is shared too, so the skill rules fail closed.
    """
    return not is_personal_instance(instance)


def store_ask_instances(instance: str) -> tuple[str, ...]:
    """The store keys that a rehydrate of the dir of *instance* restores.

    A tenant dir also restores this tenant's older rows (``instance=''``,
    ``executor._rehydrate_target``). Every other dir restores its own key only.
    """
    return (instance, "") if is_tenant_instance(instance) else (instance,)


# ── The thread's own folders and run data (D86, maf_coding_engine §16.3, H-227) ──

#: A thread slug: the readable part and the 8 hex digits of :func:`instance_slug`.
_THREAD_SLUG_RE = re.compile(
    r"(?P<readable>[A-Za-z0-9](?:[A-Za-z0-9._-]*[A-Za-z0-9])?)-(?P<digest>[0-9a-f]{8})"
)

#: The dir under :func:`state_root` that holds the run data of every thread.
#: Its name starts with a dot, so it can never be an agent name
#: (:data:`AGENT_NAME_RE`), and no workspace route can ever serve it.
RUN_DATA_DIR = ".run-data"


def is_thread_slug(name: object) -> bool:
    """True when *name* is the :func:`instance_slug` of a plain thread id.

    A plain id (a UUID, as the chat sends) is its own readable part, so the
    digest of that part must match. A folder name that only looks like a
    slug fails the digest, so a member's own ``outputs/q3-20240101`` folder
    is never taken for a thread's.
    """
    if not isinstance(name, str):
        return False
    m = _THREAD_SLUG_RE.fullmatch(name)
    if m is None:
        return False
    digest = hashlib.sha256(m["readable"].encode("utf-8")).hexdigest()[:8]
    return digest == m["digest"]


def thread_slug(thread_id: object) -> str:
    """The folder name of a thread's own outputs: :func:`instance_slug` of its id.

    Raises ``ValueError`` for an id that :func:`is_thread_slug` cannot
    recognise again. That id gets no sandbox, so every thread folder on disk
    is one that the session routes can tell apart from any other folder.
    """
    raw = str(thread_id or "").strip()
    slug = instance_slug(raw) if raw else ""
    if not slug or not is_thread_slug(slug):
        raise ValueError(f"not a plain thread id: {raw[:80]!r}")
    return slug


#: The kept folders that hold one folder per thread in a shared agent's
#: tenant dir (§16.3 and H-227): the uploads and the outputs of each chat.
THREAD_HEADS = ("inputs", "outputs")


def _rel_parts(rel: object) -> list[str]:
    return [p for p in str(rel or "").replace("\\", "/").split("/") if p not in ("", ".")]


def thread_outputs_rel(thread_id: object) -> str:
    """``outputs/<thread slug>``, relative to the working dir."""
    return f"outputs/{thread_slug(thread_id)}"


def thread_inputs_rel(thread_id: object) -> str:
    """``inputs/<thread slug>``, relative to the working dir (H-227).

    The uploads of one chat in a shared agent's tenant dir. The broker mounts
    it at ``/workspace/inputs``, and ``TenantFileStore`` maps ``inputs/`` to it.
    """
    return f"inputs/{thread_slug(thread_id)}"


def upload_dir_rel(instance: object, thread_id: object) -> str:
    """Where a chat upload lands, relative to the workspace root (H-229).

    THE one rule. The upload route writes there, and ``read_attachment``
    reads there, so the two cannot disagree. It takes the thread folder from
    :func:`thread_slug`, the same slug as :func:`thread_outputs_rel`.

    * A shared agent's tenant dir (``o:<org>``) is one folder for every member
      of the organization. So an upload lands in ``inputs/<thread slug>/``,
      and ``read_attachment`` reads it only in a run of that thread (D12).
      Since H-227 the session routes, the file store and the container keep
      to that folder too.
    * Any other workspace keeps ``inputs/``. A personal agent's dir holds only
      its member's files.

    A tenant dir with an id that is not a plain thread id raises
    ``ValueError``, so the caller fails closed.
    """
    if is_tenant_instance(instance):
        return thread_inputs_rel(thread_id)
    return "inputs"


def thread_scoped_rel(rel: str, thread_id: object) -> str:
    """*rel* moved into the thread's own folder, for a shared agent's tenant dir (H-227).

    ``outputs/report.md`` gives ``outputs/<thread slug>/report.md``, and
    ``inputs/x`` gives ``inputs/<thread slug>/x``. A bare ``outputs`` gives
    the thread's folder itself. A path that is already in a thread folder
    stays as it is, so the caller still refuses the folder of another thread
    (:func:`refused_write`, :func:`is_other_thread_rel`). Any other path
    stays as it is.

    The caller checks containment first, so *rel* holds no ``..``. Raises
    ``ValueError`` for a thread id that names no folder, so the caller fails
    closed.
    """
    parts = _rel_parts(rel)
    if not parts or parts[0] not in THREAD_HEADS:
        return "/".join(parts)
    if len(parts) >= 2 and is_thread_slug(parts[1]):
        return "/".join(parts)
    return "/".join([parts[0], thread_slug(thread_id), *parts[1:]])


def thread_package_rel(thread_id: object, name: str) -> str:
    """``outputs/<thread slug>/<name>``: where ``package_artifacts`` puts a zip.

    THE one rule for a chat's packages, in EVERY kind of working dir, also a
    personal or a team one. A zip is never in the blob store, so the chat
    delete finds it by this place (``workspace._purge_thread_files``), and
    the file route tells an expired package by it (:func:`is_thread_package_rel`).
    Raises ``ValueError`` for a thread id that names no folder.
    """
    if not name or "/" in name or "\\" in name or not name.lower().endswith(".zip"):
        raise ValueError(f"not a package name: {name[:80]!r}")
    return f"{thread_outputs_rel(thread_id)}/{name}"


def is_thread_package_rel(rel: str, thread_id: object) -> bool:
    """True when *rel* is a package of *thread_id*: a ``.zip`` right in its folder."""
    parts = _rel_parts(rel)
    try:
        own = thread_slug(thread_id)
    except ValueError:
        return False
    return (
        len(parts) == 3 and parts[0] == "outputs" and parts[1] == own
        and parts[2].lower().endswith(".zip")
    )


def run_data_rel(organization_id: object, thread_id: object) -> str:
    """``.run-data/<org slug>/<thread slug>``, relative to :func:`state_root`."""
    org = str(organization_id or "").strip()
    if not org:
        raise ValueError("run data needs an organization id")
    return f"{RUN_DATA_DIR}/{instance_slug(org)}/{thread_slug(thread_id)}"


# ── The kept folder: the files of a deleted chat (WS-60 AM-10, D162.8) ──────
#
# A client chooses a chat's id, so a deleted chat's thread folders must leave
# the reach of a new chat with the same id (H-227). With the artifact registry
# on, the delete MOVES the stored files to ``outputs/.kept/<kept id>/``, and
# only the registry reads them there. :func:`kept_rel` is the one layout. The
# kept id names the delete, so the thread slug drops out of the path:
#
# =========================  =========================================
# Path in the working dir    Kept path
# =========================  =========================================
# ``inputs/<slug>/a.pdf``    ``outputs/.kept/<id>/inputs/a.pdf``
# ``outputs/<slug>/a.md``    ``outputs/.kept/<id>/outputs/a.md``
# ``outputs/a.md`` (loose)   ``outputs/.kept/<id>/loose/outputs/a.md``
# =========================  =========================================
#
# A loose file keeps its own head under ``loose/``, so it never takes the name
# of a thread file.
#
# A kept path is a key of the store and never a file on disk: the rehydrate
# leaves it out (``acb_memory.blob_store``). So no working dir, no container
# and no quota holds a kept file.
#
# ⚠️ No thread slug can be ``.kept``: :func:`instance_slug` strips a leading
# dot, and :data:`_THREAD_SLUG_RE` needs a letter or a digit first. The name
# starts with a dot, so :func:`is_blocked_rel` refuses it in every reader, and
# ``TenantFileStore`` refuses a dot part. :func:`is_other_thread_rel` names it
# another chat's folder for every caller.

#: The folder under ``outputs/`` that holds the kept files of deleted chats.
KEPT_DIR = ".kept"
#: The path prefix of every kept file. ``acb_memory.blob_store`` keeps a copy
#: of it for its SQL, and ``tests/unit/test_am10_kept_chat_files.py`` checks
#: that the two agree.
KEPT_PREFIX = f"outputs/{KEPT_DIR}/"

_KEPT_ID_RE = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def kept_rel(kept_id: str, rel: str = "", slug: str | None = None) -> str:
    """Where a deleted chat's file goes: the ONE layout of the kept folder.

    *kept_id* is a lower-case UUID that the server made. *rel* is the file's
    path in its working dir, and *slug* is the chat's thread slug. A path in
    the chat's own thread folder, ``<head>/<slug>/...``, goes to
    ``outputs/.kept/<id>/<head>/...``. Any other path goes to
    ``outputs/.kept/<id>/loose/<rel>``. An empty *rel* gives the kept folder.
    Raises ``ValueError`` for any other id, or for a *rel* that is kept already.
    """
    if not isinstance(kept_id, str) or not _KEPT_ID_RE.fullmatch(kept_id):
        raise ValueError("not a kept id")
    parts = _rel_parts(rel)
    if is_kept_rel("/".join(parts)):
        raise ValueError("the path is already kept")
    if not parts:
        tail: list[str] = []
    elif slug and len(parts) >= 2 and parts[0] in THREAD_HEADS and parts[1] == slug:
        tail = [parts[0], *parts[2:]]
    else:
        tail = ["loose", *parts]
    return "/".join(["outputs", KEPT_DIR, kept_id, *tail])


def is_kept_rel(rel: str) -> bool:
    """True when *rel* lies in the kept folder, ``outputs/.kept/``."""
    parts = _rel_parts(rel)
    return (
        len(parts) >= 2 and parts[0].lower() == "outputs"
        and parts[1].lower() == KEPT_DIR
    )


def is_other_thread_rel(rel: str, own_slug: str | None) -> bool:
    """True when *rel* lies in the folder of a thread that is not *own_slug*.

    The ONE rule for "another chat's folder": its output folder (§16.3) and,
    since H-227, its upload folder, ``inputs/<thread slug>/``. The session
    routes, ``write_artifact``, ``share_artifact`` and ``save_note`` all ask it.
    The kept folder of deleted chats (:func:`is_kept_rel`, AM-10) is another
    chat's folder for every session.
    """
    if is_kept_rel(rel):
        return True
    parts = _rel_parts(rel)
    return (
        len(parts) >= 2 and parts[0] in THREAD_HEADS
        and is_thread_slug(parts[1]) and parts[1] != own_slug
    )


def is_loose_rel(rel: str) -> bool:
    """True when *rel* lies in ``inputs/`` or ``outputs/`` but in no thread folder (H-227).

    In a shared agent's tenant dir, such a file comes from before the thread
    folders: an S8 document in the flat ``outputs/``, or an upload in the
    flat ``inputs/``. The session routes serve it only to a session that the
    blob history shows wrote those bytes.
    """
    parts = _rel_parts(rel)
    return len(parts) >= 2 and parts[0] in THREAD_HEADS and not is_thread_slug(parts[1])


def thread_file_parts(rel: object) -> tuple[list[str], str] | None:
    """The parts of ``<inputs|outputs>/<thread slug>/<file>`` and the chat id
    that the slug names, else ``None`` (task 3598).

    THE one shape rule of a file of a chat folder. The gateway resolver
    (``workspace._chat_path_parts``) and the email tool's rewrite of a bare
    path to an ``artifact:`` ref both use it. It reads no disk and no store.

    A NUL, an absolute path, a drive, a ``..`` or ``.`` part, a head that is
    not ``inputs`` or ``outputs`` in lower case, and a path with no file
    below the slug give ``None``. The slug must be the exact slug of its id
    (:func:`thread_slug`), so one slug names one chat.
    """
    text = str(rel or "").replace("\\", "/")
    if "\x00" in text or text.startswith("/") or (len(text) > 1 and text[1] == ":"):
        return None
    parts = [p for p in text.split("/") if p != ""]
    if any(p in (".", "..") for p in parts):
        return None
    if len(parts) < 3 or parts[0] not in THREAD_HEADS or not is_thread_slug(parts[1]):
        return None
    session_id = parts[1].rsplit("-", 1)[0]
    try:
        return (parts, session_id) if thread_slug(session_id) == parts[1] else None
    except ValueError:
        return None


# ── Names that no reader serves (the gateway's file routes, package_artifacts) ──
#
# ONE rule for the secret and junk names of a working dir. It lived in
# ``gateway.routes.workspace`` until 2026-10-11. ``package_artifacts`` must
# leave out the same files that the file routes refuse, and a package sits
# below the gateway in the import graph, so the rule moved here. The gateway
# keeps its old names as aliases. Fence: ``tests/unit/test_package_artifacts.py``.

#: Dirs left out wherever they appear: VCS, dependency, build and cache noise.
EXCLUDED_DIRS = frozenset({
    "__pycache__", "node_modules", ".git", ".mypy_cache", ".pytest_cache",
    ".ruff_cache", ".venv", "venv", ".next", ".turbo", ".cache", "dist",
    "build", ".idea", ".vscode", "coverage", ".nyc_output", "test-results",
    "playwright-report", ".pnpm-store", ".gradle", ".terraform",
    "site-packages", ".egg-info",
})

#: File suffixes that no reader serves: compiled junk, and key or cert material.
EXCLUDED_FILE_SUFFIXES = (".pid", ".pem", ".key", ".crt", ".pyc", ".pyo")

#: Substrings that mark a file name as secret or credential material.
SECRET_FILE_MARKERS = ("token_cache", "credential", "secret", "id_rsa", "id_ed25519")


def is_hidden_or_secret_name(name: str) -> bool:
    """True if *name* is a dotfile, a secret or credential, or a compiled-junk file.

    Every dotfile (``.env``, ``.zoho_token_cache.json``, ``.git-credentials``)
    is hidden. That is the first guard against a secret in the root of a
    working dir.
    """
    if name.startswith("."):
        return True
    if name.endswith(EXCLUDED_FILE_SUFFIXES):
        return True
    low = name.lower()
    return any(m in low for m in SECRET_FILE_MARKERS)


def is_blocked_rel(rel_path: str) -> bool:
    """True if *rel_path* points into excluded or secret territory.

    A dot dir or an excluded dir at any depth, or a secret, dot or junk name.
    An empty path is blocked too.
    """
    parts = [p for p in rel_path.replace("\\", "/").split("/") if p not in ("", ".")]
    if not parts:
        return True
    for seg in parts[:-1]:
        if seg.startswith(".") or seg in EXCLUDED_DIRS:
            return True
    return is_hidden_or_secret_name(parts[-1])


# ── The author of a skill (review P1, fix round 1; the member id, WS-43v) ────

#: The skills of a working dir, relative to it.
SKILLS_REL = "agent-data/skills"
#: A skill folder records the member who made it, in this file. A sandboxed
#: run loads, and runs the scripts of, only the skills of its OWN member, so
#: no member's skill text or code reaches another member's run. Every writer
#: of a working dir refuses to write this name, so only a host writer can make
#: it, and only for the member who first writes into the folder.
SKILL_AUTHOR_MARKER = ".metorite-author"

#: The marker holds an OPAQUE member id, never the address (WS-43v, the
#: WS43-E16 hygiene rule). The id is an HMAC of the lower-cased address under
#: ``gateway_session_secret``, and this purpose string starts the MAC input,
#: so no other value that the secret signs can pass as an author id.
#:
#: Why not a member UUID: ``UserContext.user_id`` is ``app_user.id`` with
#: IDENTITY_CUTOVER off and ``user_identity.id`` with it on, two UUID spaces,
#: so a marker keyed on it would orphan every skill on the flag flip. The run
#: binding carries only the address, from the session (R5).
#:
#: A new secret orphans every skill: no member then owns it. That fails
#: closed, and the author makes the skill again.
SKILL_AUTHOR_PURPOSE = "metorite-skill-author:v1"
_AUTHOR_ID_PREFIX = "m1."
_AUTHOR_ID_RE = re.compile(r"m1\.[A-Za-z0-9_-]{43}")
_MARKER_LIMIT = 1024

#: What a skill folder is to one member: no marker, the member's own, or not
#: the member's. An unreadable, empty or unknown marker is FOREIGN.
SKILL_UNCLAIMED = "unclaimed"
SKILL_MINE = "mine"
SKILL_FOREIGN = "foreign"


def skill_top_rel(rel: str) -> str | None:
    """``agent-data/skills/<top>`` for a path inside a skill folder, else ``None``."""
    parts = [p for p in str(rel or "").replace("\\", "/").split("/") if p not in ("", ".")]
    if len(parts) >= 4 and parts[0] == "agent-data" and parts[1] == "skills":
        return f"{SKILLS_REL}/{parts[2]}"
    return None


def _member_address(member: str | None) -> str:
    return str(member or "").strip().lower()


def _author_secret() -> str | None:
    """``gateway_session_secret``, or ``None`` when it is empty or public.

    A public secret is no secret (``acb_auth.member_proof``): an HMAC under it
    is a hash that anyone can compute, so no member id comes from it.
    """
    try:
        from acb_auth.member_proof import PUBLIC_DEFAULT_SECRETS
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "gateway_session_secret", "") or "").strip()
    except Exception:  # no settings means no id, never a crash
        return None
    if not raw or raw in PUBLIC_DEFAULT_SECRETS:
        return None
    return raw


def skill_author_id(member: str | None) -> str | None:
    """The opaque id that a skill marker holds for *member*, or ``None``.

    ``None`` when there is no member, or when the server has no usable
    secret. Then no skill is the member's, and no skill folder can be claimed.
    """
    who = _member_address(member)
    secret = _author_secret()
    if not who or secret is None:
        return None
    mac = hmac.new(
        secret.encode("utf-8"), f"{SKILL_AUTHOR_PURPOSE}\n{who}".encode(), hashlib.sha256,
    ).digest()
    return _AUTHOR_ID_PREFIX + base64.urlsafe_b64encode(mac).decode("ascii").rstrip("=")


def skill_owner(
    workspace: Path, top_rel: str, member: str | None, *,
    upgraded: list[tuple[str, bytes]] | None = None,
) -> str:
    """What the skill folder *top_rel* is to *member*: one of the ``SKILL_*`` values.

    The marker is read with the safe opener. No marker is UNCLAIMED. The
    member's own id is MINE. Each other case is FOREIGN, and that includes a
    link, a read error, an empty marker, an unknown value and the id of
    another member, so the rule fails closed.

    A marker from before WS-43v holds an address. It is MINE only when it is
    THIS member's address, and it is FOREIGN for every other member. With a
    list in *upgraded*, the marker is rewritten to the member's id, and
    ``(marker rel, bytes)`` goes in the list, so the caller can mirror it to
    the blob store. Without a list, the marker does not change.
    """
    from acb_skills import safe_open

    marker = f"{top_rel}/{SKILL_AUTHOR_MARKER}"
    try:
        raw = safe_open.read_bytes(Path(workspace), marker, limit=_MARKER_LIMIT)
    except (safe_open.UnsafePath, OSError):
        return SKILL_FOREIGN
    if raw is None:
        return SKILL_UNCLAIMED
    try:
        value = raw.decode("utf-8").strip()
    except UnicodeDecodeError:
        return SKILL_FOREIGN
    mine = skill_author_id(member)
    if not value or mine is None:
        return SKILL_FOREIGN
    if _AUTHOR_ID_RE.fullmatch(value):
        return SKILL_MINE if hmac.compare_digest(value, mine) else SKILL_FOREIGN
    if run_member_address(value) is None or value.lower() != _member_address(member):
        return SKILL_FOREIGN
    if upgraded is not None:
        data = mine.encode("ascii")
        try:
            # A temp file and a rename, so a reader sees the old marker or the
            # new one, and a failed write leaves the old marker as it was.
            safe_open.replace_bytes(Path(workspace), marker, data)
        except safe_open.UnsafePath:
            return SKILL_FOREIGN
        except OSError:
            return SKILL_MINE  # this read proved the author; the next one tries again
        upgraded.append((marker, data))
    return SKILL_MINE


#: A skill folder name that can be a mount target as it is: no dot first, no
#: separator, and no character that a ``--mount`` spec cannot hold.
_SKILL_NAME_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9._-]{0,127}")
#: Why a skill folder name is refused. The model reads it, so it says the rule.
SKILL_NAME_RULE = (
    "a skill folder name may hold only ASCII letters, digits, '.', '_' and '-', "
    "must not start with '.' or '-', and must be at most 128 characters"
)


def own_skill_names(workspace: Path, member: str | None) -> tuple[str, ...]:
    """The skill folders of *workspace* that are *member*'s own, sorted.

    The sandbox mounts exactly these (``sandbox_broker.projects_mounts``), so
    a container sees no skill of another member. A folder whose name cannot
    be a mount target is left out. A link at ``agent-data``, at
    ``agent-data/skills`` or at a folder gives nothing for that path.
    """
    from acb_skills import safe_open

    if skill_author_id(member) is None:
        return ()
    try:
        entries = safe_open.list_dir(Path(workspace), SKILLS_REL)
    except (safe_open.UnsafePath, OSError):
        return ()
    names = []
    for name, kind in entries or ():
        if kind != "dir" or not _SKILL_NAME_RE.fullmatch(name):
            continue
        if skill_owner(workspace, f"{SKILLS_REL}/{name}", member) == SKILL_MINE:
            names.append(name)
    return tuple(sorted(names))


class SkillClaimRefusal(enum.Enum):
    """Why :func:`claim_skill` refused a skill folder (H-245 review, P2).

    * ``FOREIGN``: the folder has the marker of another member, or another
      member claimed it first (a race). Only this reason says "another member".
    * ``IN_USE``: no marker, but the name is taken. The folder holds files
      (:func:`skill_folder_orphaned`), or the blob store holds rows under it.
    * ``STORE_UNREAD``: the blob store did not answer, so no name is free.
    """

    FOREIGN = "foreign"
    IN_USE = "in_use"
    STORE_UNREAD = "store_unread"


#: The text that a member (the Files routes) and the model (the file store)
#: read for each refusal. It says what happened and the next step
#: (``workbench/control_plane/DESIGN_SYSTEM.md`` §10).
SKILL_REFUSAL_TEXT = {
    SkillClaimRefusal.FOREIGN: "That skill belongs to another member.",
    SkillClaimRefusal.IN_USE: "That skill name is in use. Pick another name.",
    SkillClaimRefusal.STORE_UNREAD: (
        "This server cannot check that skill name right now, so nothing was "
        "saved. Try again in a minute."
    ),
}


class SkillOwnedElsewhere(PermissionError):
    """:func:`claim_skill` refused the skill folder. :attr:`reason` says why.

    The reason is FOREIGN unless the raiser names another one, so a raise
    with no reason never reads as a free name.
    """

    def __init__(
        self, message: str = "", *, reason: SkillClaimRefusal = SkillClaimRefusal.FOREIGN,
    ) -> None:
        super().__init__(message or SKILL_REFUSAL_TEXT[reason])
        self.reason = reason

    @property
    def member_text(self) -> str:
        """The text of :data:`SKILL_REFUSAL_TEXT` for :attr:`reason`."""
        return SKILL_REFUSAL_TEXT[self.reason]


class SkillNameRefused(ValueError):
    """A new skill folder has a name that the sandbox cannot mount.

    Its text is the refusal that the model reads: ``Refused: <the rule>.``
    """

    def __init__(self) -> None:
        super().__init__(f"Refused: {SKILL_NAME_RULE}.")


def refused_write(
    workspace: Path, rel: str, *, member: str | None, thread_id: str | None = None,
    own_slug: str | None = None,
) -> str | None:
    """Why a host writer may not write *rel* in a working dir, or ``None``.

    1. The author marker itself is reserved.
    2. The output or upload folder of another thread is not this run's (§16.3,
       H-227). The own folder is *own_slug*, else the slug of *thread_id*.
    3. A skill folder that is not this member's is refused: another member's,
       and one with a marker that cannot be read (:func:`skill_owner`).

    The name rule of a NEW skill folder is :func:`claim_skill`'s, so a folder
    made before the rule still changes and deletes.
    """
    parts = [p for p in str(rel or "").replace("\\", "/").split("/") if p not in ("", ".")]
    if parts and parts[-1] == SKILL_AUTHOR_MARKER:
        return "that file name is reserved"
    own = own_slug or (instance_slug(str(thread_id)) if thread_id else None)
    if is_other_thread_rel(rel, own):
        return "that folder belongs to another chat"
    top = skill_top_rel(rel)
    if top is not None and skill_owner(workspace, top, member) == SKILL_FOREIGN:
        return "that skill belongs to another member"
    return None


def skill_folder_orphaned(workspace: Path, top_rel: str) -> bool:
    """True when the skill folder *top_rel* holds an entry and no marker.

    Such a folder came from a writer that records no author, from before
    PR #603, or from a rehydrate that failed part way and brought back a
    member's files with no marker. In a shared dir, no member may take it
    (:func:`claim_skill`), and the file store reads none of it (H-245 step 1). A folder that
    cannot be listed (a link, a read error) is orphaned too, so the rule fails
    closed. A missing or empty folder is not.
    """
    from acb_skills import safe_open

    try:
        held = safe_open.list_dir(Path(workspace), top_rel)
    except (safe_open.UnsafePath, OSError):
        return True
    names = {name for name, _kind in held or ()}
    return bool(names) and SKILL_AUTHOR_MARKER not in names


def _store_refusal(
    workspace: Path, top_rel: str, organization_id: str | None, instance: str,
) -> SkillClaimRefusal | None:
    """Why the blob store keeps *top_rel* from a new author, or ``None``.

    H-245 step 2. The disk is a cache of the store, so a folder that the disk
    lost can still be another member's. ``IN_USE`` when the store holds a
    row under the folder, ``STORE_UNREAD`` when it cannot say, and ``None``
    when it holds none.

    The key is *instance*, the store key of the run's mirror, from the
    caller's binding. It never comes from the dir's ``.cc-instance`` marker:
    a container writes the dir that it mounts.

    The ask binds every shared dir (:func:`is_shared_instance`): a tenant dir
    and a team dir. It asks for the keys that a rehydrate of the dir restores
    (:func:`store_ask_instances`). A personal dir (``u:``) holds only its
    member's files, so the ask protects nothing there, and a store outage must
    not block a personal skill. The tenant is *organization_id*, else the
    bound one. Only a process with no store reads as "no row".
    """
    if not is_shared_instance(instance):
        return None
    try:
        from acb_memory import blob_store
    except ImportError:
        return None  # no store in this process, so nothing can come back
    agent, _marked = workspace_blob_key(workspace)
    try:
        held = blob_store.has_rows_under(
            agent, top_rel, instances=store_ask_instances(instance),
            organization_id=organization_id,
        )
    except Exception as exc:  # no answer is a refusal
        from acb_common import get_logger

        get_logger("acb_skills.agent_paths").warning(
            "skill_claim.store_unread", agent=agent, error=type(exc).__name__,
        )
        return SkillClaimRefusal.STORE_UNREAD
    return SkillClaimRefusal.IN_USE if held else None


def claim_skill(
    workspace: Path, rel: str, member: str | None, *, instance: str,
    organization_id: str | None = None,
) -> tuple[str, bytes] | None:
    """Record *member* as the author of the skill folder of *rel*, when none is.

    Returns ``(marker rel, bytes)`` when it wrote the marker, so the caller can
    mirror it to the blob store, else ``None``. It also writes the marker when
    it upgrades this member's own address marker to the member id.

    Raises ``ValueError`` when there is no member id (no member, or no usable
    secret), because a skill with no author never loads. Raises
    :class:`SkillOwnedElsewhere` when the folder is not this member's,
    also when another member claimed it between the check and the write. It
    raises it too, in a shared dir (:func:`is_shared_instance`), for a folder
    with files and no marker (:func:`skill_folder_orphaned`), and for a folder
    that the blob store still holds or cannot answer for (:func:`_store_refusal`).
    In a personal dir, its member claims an unmarked folder.
    Its :attr:`~SkillOwnedElsewhere.reason` says which. So ``None`` always
    means "this member's folder", and the caller may write.

    *instance* is the store key of the dir, from the caller's binding. It has
    no default, so a caller that leaves it out fails at once (task 618, F3).
    """
    top = skill_top_rel(rel)
    if top is None:
        return None
    upgraded: list[tuple[str, bytes]] = []
    owner = skill_owner(workspace, top, member, upgraded=upgraded)
    if owner == SKILL_FOREIGN:
        raise SkillOwnedElsewhere("that skill belongs to another member")
    if owner == SKILL_MINE:
        return upgraded[0] if upgraded else None
    # A new skill folder must have a name that the sandbox can mount, so no
    # skill lists in the prompt that cannot run (:data:`SKILL_NAME_RULE`).
    if not _SKILL_NAME_RE.fullmatch(top.rsplit("/", 1)[-1]):
        raise SkillNameRefused
    who = skill_author_id(member)
    if who is None:
        raise ValueError("a skill needs a member who makes it")
    from acb_skills import safe_open

    # A folder that already holds files and no marker came from a writer that
    # records no author, or from before PR #603. In a shared dir the routes and
    # the file store hide it from every member, so no member may take it and
    # read what is in it. A personal dir (``u:``) holds only its member's files,
    # and the Files routes write no marker there, so its member claims the
    # folder (H-245 review, P1).
    if is_shared_instance(instance) and skill_folder_orphaned(workspace, top):
        raise SkillOwnedElsewhere(
            "that skill folder has no author, so no member can take it",
            reason=SkillClaimRefusal.IN_USE,
        )
    # The disk can lose a folder that the store still holds. A later rehydrate
    # would put those files in this member's folder (H-245 step 2).
    held = _store_refusal(workspace, top, organization_id, instance)
    if held is not None:
        raise SkillOwnedElsewhere(SKILL_REFUSAL_TEXT[held], reason=held)
    marker = f"{top}/{SKILL_AUTHOR_MARKER}"
    data = who.encode("ascii")
    try:
        safe_open.write_bytes(Path(workspace), marker, data, exclusive=True)
    except FileExistsError:
        # Another writer made the marker after the check. It is this member's
        # only when it holds this member's id.
        if skill_owner(workspace, top, member) == SKILL_MINE:
            return None
        raise SkillOwnedElsewhere("that skill belongs to another member") from None
    return marker, data


def agent_code_dir(agent_name: str) -> Path:
    """The agent's source checkout — shared by every user of the agent.

    Equals ``{agents_clone_dir}/repos/{agent_name}``, which is what
    ``loader.load_agent`` always clones to and what
    ``gateway.routes.workspace._canonical_workspace_dir`` already returns.
    """
    return clone_root() / require_agent_name(agent_name)


def agent_state_dir(agent_name: str, instance: str = "") -> Path:
    """The working directory for one tenant of *agent_name*.

    ``instance=""`` returns :func:`agent_code_dir` unchanged — see the module
    docstring. Any other key returns a private directory that holds only the
    three durable folders (``agent-data``/``inputs``/``outputs``, i.e.
    ``blob_store.STORE_FOLDERS``) and never any source.

    Pure path arithmetic — use :func:`ensure_state_dir` when the directory
    should exist (it also stamps the instance marker).
    """
    if not instance:
        return agent_code_dir(agent_name)
    return state_root() / require_agent_name(agent_name) / instance_slug(instance)


def ensure_state_dir(agent_name: str, instance: str = "") -> Path:
    """:func:`agent_state_dir`, created and stamped with its instance marker.

    The marker is what lets :func:`workspace_blob_key` map the directory back
    to its partition later. For the shared key this is a no-op resolver call:
    the clone dir is the loader's concern and gets no marker.
    """
    d = agent_state_dir(agent_name, instance)
    if instance:
        d.mkdir(parents=True, exist_ok=True)
        marker = d / _INSTANCE_MARKER
        try:
            if not marker.exists():
                marker.write_text(instance, encoding="utf-8")
        except OSError:
            # The directory itself exists; blob writes fall back to the
            # slug-less key only if the marker also can't be read later.
            pass
    return d


def workspace_blob_key(workspace: Path | str) -> tuple[str, str]:
    """``(agent_name, instance)`` for any workspace directory.

    A clone dir's basename IS the agent name (the loader clones with
    ``clone_as=agent_name``); a state dir carries the agent name one level up
    and its instance in the marker. This is the single mapping the gateway's
    write-through mirrors use, so a file edited in the file manager lands in
    the SAME partition the run that created it used — regardless of who is
    looking at the directory.
    """
    p = Path(workspace)
    if p.parent.parent == state_root():
        agent = p.parent.name
        try:
            instance = (p / _INSTANCE_MARKER).read_text(encoding="utf-8").strip()
        except OSError:
            instance = ""
        return agent, instance
    return p.name, ""
