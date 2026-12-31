"""Put one file that a tool already holds into THIS chat's input folder.

FILES-1 (task 5624, owner 2026-12-08). The chat could read the TEXT of an
email attachment, and it could not keep the file. So a zip of "the two
notices" held two text copies. :func:`save_chat_input` takes the bytes that a
tool fetched and puts them in ``inputs/<thread slug>/``. The model never sees
the bytes, and ``package_artifacts`` can then zip the real file.

**No new rule and no new file writer.** The name goes through
``package_artifacts.entry_name`` and ``agent_paths.is_blocked_rel``. The write
goes through :mod:`acb_skills.safe_open` (no link at any depth, no replace),
under the broker's dir lock and its quota, as ``package_artifacts`` writes.
The file is mirrored to the blob store, as a chat upload is, and shown through
``write_artifact.announce_file``.

**A chat that read a team chat** saves only where no other person reads
(FILES-3c, ``team_chats.md`` §7.15.7 item 13). ``team_chat_write_refusal`` is the
one rule, and it binds the save of a mail file too. Fence:
``tests/unit/test_team_chats_files.py``.

**Which folder.** The folder of a chat upload (``agent_paths.upload_dir_rel``,
H-229). In a shared agent's tenant dir that is ``inputs/<thread slug>/``: no
other chat can name the file, and the delete of the chat removes it. A
personal or team dir keeps ``inputs/``, as an upload there does, because the
chat delete does not clear a thread folder in such a dir. The tenant, the
member, the chat and the working dir come from the run's bound artifact
context, never from a tool argument (R5).

Flag: ``EMAIL_SAVE_ATTACHMENT_ORGS`` (:func:`save_attachment_on`).
Fence: ``tests/unit/test_email_save_attachment.py``.
"""
from __future__ import annotations

import asyncio
import hashlib
import mimetypes
import re
from collections.abc import Mapping
from pathlib import Path, PurePosixPath
from typing import Any

from acb_skills.attachment_text import CHAT_MAX_FILE_BYTES

#: The largest file that a tool saves into a chat. The same 50 MB as one chat
#: upload (``attachment_text.CHAT_MAX_FILE_BYTES``).
MAX_INPUT_BYTES = CHAT_MAX_FILE_BYTES
#: The most bytes of a saved file name. A file system allows 255.
_MAX_NAME_BYTES = 180
#: Why a chat that read a team chat saves nothing here. The words of the
#: writers name ``outputs/``, and this save has one folder only.
TEAM_CHAT_SAVE_REFUSED = (
    "This chat used a team chat, and other people can read the folder that keeps the "
    "files of this chat. So nothing was saved."
)
CHAT_SAVE_NOT_CHECKED = "This chat could not be checked, so nothing was saved. Try again."


def save_attachment_on(org: object = None) -> bool:
    """True when ``EMAIL_SAVE_ATTACHMENT_ORGS`` names *org*. THE reader.

    *org* defaults to the bound tenant. A comma list of org ids, or ``*`` for
    each one. Empty means off, the default. It reads the settings on each
    call, so a flag reload (``docs/flag_reload.md``) applies a change with no
    restart. It fails closed.
    """
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "email_save_attachment_orgs", "") or "")
        entries = {part.strip().lower() for part in raw.split(",") if part.strip()}
        if not entries:
            return False
        if "*" in entries:
            return True
        if not org:
            from acb_common.db import current_tenant

            org = current_tenant()
        return bool(org) and str(org).strip().lower() in entries
    except Exception:
        return False


def input_name(name: object) -> str | None:
    """The file name to save under, or ``None`` for a name that is refused.

    A name that climbs (a ``..`` part) is refused. Every separator, colon and
    control character of any other name becomes ``_``.
    """
    from acb_skills.package_artifacts import entry_name

    raw = str(name or "").strip() or "attachment"
    if any(part.strip() == ".." for part in re.split(r"[\\/]", raw)):
        return None
    clean = entry_name([raw])
    suffix = PurePosixPath(clean).suffix
    if len(suffix.encode()) > 20:
        suffix = ""
    stem = clean[: len(clean) - len(suffix)]
    room = _MAX_NAME_BYTES - len(suffix.encode())
    stem = stem.encode()[:room].decode("utf-8", "ignore").rstrip(" .")
    return f"{stem or 'attachment'}{suffix}"


def _refusal(ctx: Mapping[str, Any]) -> str | None:
    """Why this run may not save a file, or ``None``."""
    from acb_skills.write_artifact import DELIVER_TO

    if not ctx.get("workspace_root"):
        return "No workspace is configured for this run, so nothing was saved."
    if isinstance(ctx.get(DELIVER_TO), Mapping):
        return (
            "An agent that another chat called cannot save into that chat. Return "
            "the email id, and the agent of that chat saves the file."
        )
    if ctx.get("batch_thread") is True or not ctx.get("session_id"):
        return "This run has no chat, so there is no folder to save into."
    return None


def _publish(root: Path, rel: str, data: bytes) -> str:
    """Write *data* at *rel*, or at ``name (n).ext``. The path taken.

    A file at one of those names with the same bytes is the same save, so it
    is kept and nothing is written.
    """
    from acb_skills import safe_open
    from acb_skills.write_artifact import _holds_same

    p = PurePosixPath(rel)
    names = [rel] + [str(p.with_name(f"{p.stem} ({n}){p.suffix}")) for n in range(1, 100)]
    for name in names:
        if safe_open.stat_file(root, name) is None:
            break
        if _holds_same(root, name, data):
            return name
    return safe_open.publish_stream(root, names, lambda out: out.write(data))


async def save_chat_input(name: object, data: bytes) -> dict[str, Any]:
    """Save *data* as *name* in this chat's input folder.

    Returns ``{"path", "name", "size"}``, or ``{"error"}`` with nothing written.
    """
    from acb_skills import safe_open
    from acb_skills.agent_paths import is_blocked_rel, refused_write, upload_dir_rel
    from acb_skills.write_artifact import (
        CHAT_NOT_CHECKED,
        _chat_dir_guard,
        announce_file,
        artifact_context,
        mirror_to_blob_store,
        team_chat_write_refusal,
        workspace_agent_name,
    )

    ctx = artifact_context()
    refusal = _refusal(ctx)
    if refusal:
        return {"error": refusal}
    if len(data) > MAX_INPUT_BYTES:
        mb = MAX_INPUT_BYTES // (1024 * 1024)
        return {"error": f"The file is larger than {mb} MB, so nothing was saved."}
    clean = input_name(name)
    if clean is None:
        return {"error": "The file name holds '..', so nothing was saved."}
    root = Path(str(ctx["workspace_root"])).resolve()
    try:
        rel = f"{upload_dir_rel(ctx.get('instance'), ctx.get('session_id'))}/{clean}"
    except ValueError:
        return {"error": "This chat has no thread folder, so nothing was saved."}
    if is_blocked_rel(rel):
        return {"error": "That file name is never kept in a chat (hidden or secret)."}
    reason = refused_write(
        root, rel, member=ctx.get("member"), thread_id=ctx.get("session_id"),
    )
    if reason:
        return {"error": f"The file was refused: {reason}."}
    held = await team_chat_write_refusal(rel, ctx)
    if held:
        return {"error": CHAT_SAVE_NOT_CHECKED if held == CHAT_NOT_CHECKED
                else TEAM_CHAT_SAVE_REFUSED}
    try:
        async with _chat_dir_guard(root) as over_quota:
            if over_quota:
                return {"error": "The working dir is over its quota, so nothing was saved."}
            rel = await asyncio.to_thread(_publish, root, rel, data)
    except safe_open.UnsafePath:
        return {"error": "The file was refused: its folder goes through a link."}
    except FileExistsError:
        return {"error": "No free name for the file, so nothing was saved."}
    except OSError as exc:
        return {"error": f"The file could not be written: {exc.strerror or exc}."}
    # The row names the agent of the WORKING DIR. A pack call carries the name
    # of the tool's owner, and a row under that name would not come back into
    # this chat after a restart.
    await mirror_to_blob_store(
        rel, data,
        mime_type=mimetypes.guess_type(rel)[0] or "application/octet-stream",
        action="create",
        target={
            "agent_name": workspace_agent_name(root),
            "session_id": ctx.get("session_id"),
            "instance": ctx.get("instance") or "",
        },
    )
    announce_file(rel, len(data), hashlib.sha256(data).hexdigest())
    return {"path": rel, "name": rel.rsplit("/", 1)[-1], "size": len(data)}
