"""The switch of the team channel policy routes (FO-43b, task 5512).

``TEAM_CHANNELS_ORGS`` is a comma list of organization ids. ``*`` opens every
org. Empty opens none, and that is the default. :func:`team_channels_allowed`
is the one reader. It reads the value on each call, so a reload of the
settings (SIGHUP, ``docs/flag_reload.md``) applies with no restart.

The flag gates the routes of ``routes/admin/team_channel_policy.py``. It
also gates the run path: ``run_tools.open_channel_run`` opens no run, and
``adapters.send_to_channel`` and the email adapter (``email_adapter.py``)
send nothing, while the flag does not hold the org. The gate of a group
write (``routes/admin/_common.assert_group_rule_gate``) reads a stored
policy whatever the flag says. A flip on a box is gate
``enforcement-flip``, after the owner approves it (D-CHT-6).
"""

from __future__ import annotations


def team_channels_allowed(organization_id: str | None) -> bool:
    """True when ``TEAM_CHANNELS_ORGS`` holds the org, or holds ``*``.

    The org comes from the session, never from the request (R5). A fault
    reads as off, as ``integration_access_allowed`` does.
    """
    org = str(organization_id or "").strip().lower()
    if not org:
        return False
    try:
        from acb_common import get_settings

        raw = str(getattr(get_settings(), "team_channels_orgs", "") or "")
    except Exception:
        return False
    listed = {p.strip().lower() for p in raw.split(",") if p.strip()}
    return "*" in listed or org in listed
