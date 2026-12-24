"""The direct proof of a Studio write (WS-STU STU-B2c-1).

Spec: ``project-docs/specs/ai_studio.md`` §20.4 and the §14 B2c-1 row.

**What it proves.** A member's own Save, edit or move in an app screen is the
approval of that write. The workbench BFF is the one party that sees the
member's session, so it signs a header, ``X-Studio-Direct``. The action door
checks the header before it reads the body. A call is direct only when the
proof holds.

**Why a signed header.** Every caller of the gateway holds the same bearer,
``GATEWAY_INTERNAL_TOKEN``, and the orchestrator runs inside the gateway
process. So two tokens cannot tell the callers apart, and a route that only the
BFF calls proves nothing. A second key, ``STUDIO_DIRECT_KEY``, is the proof. The
workbench ``.env.local`` and the gateway ``.env`` hold it. No skill, no
workflow and no orchestrator code reads it. The fence is
``tests/unit/test_studio_direct_proof.py``.

**The header.** ``v1.<unix seconds>.<hex HMAC-SHA256>``. The HMAC covers the
version, the time, the lowercase member email, the method and the gateway path.
The window is :data:`WINDOW_S` seconds in the past and :data:`SKEW_S` seconds
in the future.

**The view (STU-E3-2a, ``ai_studio_rows/E3.md``).** A proof of version
:data:`VIEW_VERSION` (``v2``) also covers the id of the form view that sent the
call. The BFF reads it from the browser header :data:`VIEW_HEADER` and sends it
on. The HMAC of ``v2`` covers the version, the time, the email, the method, the
path and the view id. A ``v2`` proof verifies only with the view id that it
signs, so a missing view or another view is False. A ``v1`` proof stays valid
with no change, and the view header changes nothing for it. A view id matches
:data:`VIEW_PATTERN`, the view id grammar of the manifest
(``studio_manifest._DASHED``). The proof proves only what the BFF saw. The door
still checks the view against the manifest.

**The key rules** are those of ``agent_signing``. A key under 32 bytes, or
equal to ``GATEWAY_INTERNAL_TOKEN`` or ``LITELLM_MASTER_KEY``, counts as unset.
With no usable key, no proof verifies, so no write is direct.

⚠️ Every failure answers False, and the caller must not tell them apart.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import time

from acb_common import get_settings

from acb_auth.agent_signing import MIN_KEY_BYTES, _platform_secrets

__all__ = ["HEADER", "SKEW_S", "VERSION", "VIEW_HEADER", "VIEW_PATTERN", "VIEW_VERSION",
           "WINDOW_S", "binds_view", "header_value", "is_direct_proof", "sign", "usable_key",
           "verify", "view_value"]

#: The header that carries the proof.
HEADER = "X-Studio-Direct"

#: The version tag of the signed string.
VERSION = "v1"

#: The version tag of a proof that also signs a view id (STU-E3-2a).
VIEW_VERSION = "v2"

#: The header that carries the view id of a form submit (STU-E3-2a).
VIEW_HEADER = "X-Studio-View"

#: The grammar of a view id. It equals ``studio_manifest._DASHED``, and
#: ``test_studio_direct_proof.py`` holds the two equal.
VIEW_PATTERN = r"[a-z][a-z0-9_-]{0,47}"

#: How old a proof may be, in seconds.
WINDOW_S = 60

#: How far in the future a proof may be, in seconds (clock skew).
SKEW_S = 5

_FORMAT = re.compile(r"(v1|v2)\.([0-9]{1,12})\.([0-9a-f]{64})")
_VIEW = re.compile(VIEW_PATTERN)


def usable_key() -> str | None:
    """The key from the settings, or None when it counts as unset."""
    key = str(getattr(get_settings(), "studio_direct_key", "") or "").strip()
    if len(key.encode("utf-8")) >= MIN_KEY_BYTES and key not in _platform_secrets():
        return key
    return None


def _message(ts: int, email: str, method: str, path: str, view: str | None = None) -> bytes:
    head = f"{ts}\n{email.strip().lower()}\n{method.upper()}\n{path}"
    if view is None:
        return f"{VERSION}\n{head}".encode()
    return f"{VIEW_VERSION}\n{head}\n{view}".encode()


def _mac(key: str, ts: int, email: str, method: str, path: str,
         view: str | None = None) -> str:
    return hmac.new(key.encode("utf-8"), _message(ts, email, method, path, view),
                    hashlib.sha256).hexdigest()


def _good_view(view: str | None) -> bool:
    return isinstance(view, str) and _VIEW.fullmatch(view) is not None


def sign(key: str, email: str, method: str, path: str, *, view: str | None = None,
         now: float | None = None) -> str:
    """The header value for one call. With no *view* it is a ``v1`` proof. With
    a *view* it is a ``v2`` proof that signs the view id too. A view that does
    not match :data:`VIEW_PATTERN` raises ``ValueError``. The workbench has the
    twin of this function in ``lib/gateway.ts``, and a shared vector holds the
    two equal."""
    if view is not None and not _good_view(view):
        raise ValueError("A view id matches the view id pattern of the manifest.")
    ts = int(time.time() if now is None else now)
    tag = VERSION if view is None else VIEW_VERSION
    return f"{tag}.{ts}.{_mac(key, ts, email, method, path, view)}"


def _verified(value: str | None, key: str | None, email: str | None, method: str, path: str,
              view: str | None, now: float | None) -> str | None:
    """The version of *value* when it is a fresh proof made under *key*, for
    this member, method and path. A ``v2`` proof also needs *view*, the view id
    that it signs. None for every other case."""
    if not value or not key or not email:
        return None
    found = _FORMAT.fullmatch(value)
    if found is None:
        return None
    tag, ts = found.group(1), int(found.group(2))
    if tag == VIEW_VERSION and not _good_view(view):
        return None
    age = (time.time() if now is None else now) - ts
    if age > WINDOW_S or age < -SKEW_S:
        return None
    signed = view if tag == VIEW_VERSION else None
    if hmac.compare_digest(found.group(3), _mac(key, ts, email, method, path, signed)):
        return tag
    return None


def verify(value: str | None, key: str | None, email: str | None, method: str, path: str,
           *, view: str | None = None, now: float | None = None) -> bool:
    """True when *value* is a fresh proof, made under *key*, for this member,
    method and path. A ``v1`` proof ignores *view*. A ``v2`` proof is True only
    for the *view* that it signs. False for every other case."""
    return _verified(value, key, email, method, path, view, now) is not None


def binds_view(value: str | None, email: str | None, method: str, path: str, view: str | None,
               *, now: float | None = None) -> bool:
    """True when *value* is a fresh ``v2`` proof under the key of the settings
    that signs *view* (STU-E3-2a). A ``v1`` proof binds no view, so it is
    False. False when no key is usable."""
    return _verified(value, usable_key(), email, method, path, view, now) == VIEW_VERSION


def is_direct_proof(value: str | None, email: str | None, method: str, path: str,
                    view: str | None = None) -> bool:
    """:func:`verify` under the key of the settings. False when no key is usable."""
    return verify(value, usable_key(), email, method, path, view=view)


def header_value(headers: object) -> str | None:
    """The proof in *headers* (a Starlette mapping), or None."""
    getter = getattr(headers, "get", None)
    found = getter(HEADER) if callable(getter) else None
    return found if isinstance(found, str) else None


def view_value(headers: object) -> str | None:
    """The view id in *headers* (a Starlette mapping), or None. A value that
    does not match :data:`VIEW_PATTERN` is None (STU-E3-2a)."""
    getter = getattr(headers, "get", None)
    found = getter(VIEW_HEADER) if callable(getter) else None
    return found if isinstance(found, str) and _good_view(found) else None
