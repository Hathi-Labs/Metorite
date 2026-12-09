"""The compile results of the draft screens, from the browser of the author (WS-STU G16c-1).

Spec: ``project-docs/specs/ai_studio_rows/G16.md``, section "G16c design".
Only the browser of the author compiles a screen (D202.4). The page of
G16b-2 sends one result for each screen to ``PUT
/studio/packages/{id}/files/check``, and ``studio_check_screen`` reads them
with the GET of the same path. The routes are in ``routes/studio/packages.py``.
This module holds the body check and the store.

**The store (decision A).** One Redis hash for each (org, member, package,
draft hash). A field is the path of one screen, and its value is the JSON
text of one result. The key goes through the tenant wrapper
(``acb_common.tenant_redis``), under ``organization_scope`` of the session
org, so the key carries the org. It ends after :data:`CHECK_SECONDS`. No
migration and no raw client.

**The body (decision E).** A string that holds a character that no person
sees is refused, by the one rule of ``acb_skills.hidden_text`` in its strict
mode, the mode of the draft files. The error text is untrusted, so the tool
strips it again and frames it.

Fences: ``tests/unit/test_studio_screen_check.py`` and its R8 twin.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from acb_common import get_logger
from acb_common.tenant_redis import get_tenant_redis, organization_scope
from acb_common.tenant_redis import key as redis_key
from acb_skills.hidden_text import hidden_problem

_log = get_logger(__name__)

#: The namespace of the hash in the tenant Redis.
CHECK_NAMESPACE = "studio-screen-check"
#: The life of the hash: two hours after the last result.
CHECK_SECONDS = 7200
#: The most errors in one result. The page sends no more (G16b-2 decision F).
MAX_CHECK_ERRORS = 20
#: The most characters of one error. The route cuts a longer error.
CHECK_ERROR_CHARS = 300
#: The cap of the body of a result, in bytes.
MAX_CHECK_BODY_BYTES = 16 * 1024
#: The path of a screen: one name directly under ``screens/``. The same
#: shape as ``SCREEN_PATH`` of ``workbench/.../studio/draftScreens.ts``.
#: STU-CF-R2: two shapes. ``screens/<Name>.tsx`` is the flat screen of G16b-2,
#: and ``screens/<name>/index.tsx`` is the folder screen that a ``code`` view names.
SCREEN_PATH = re.compile(
    r"screens/(?:[A-Za-z0-9_][A-Za-z0-9_-]*\.tsx|[A-Za-z0-9_][A-Za-z0-9_-]*/index\.tsx)", re.ASCII)
#: STU-LAND (task 5554): main's one shape, ``screens/<Name>.tsx``, for an org off
#: ``STUDIO_CODE_FIRST_ORGS``. The routes pass ``folder=code_first_on(org)``.
FLAT_SCREEN_PATH = re.compile(r"screens/[A-Za-z0-9_][A-Za-z0-9_-]*\.tsx", re.ASCII)
#: A short version token, such as ``esbuild-wasm@0.28.1``.
VERSION_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9._@+-]{0,63}", re.ASCII)
_HASH = re.compile(r"[0-9a-f]{64}", re.ASCII)
#: Main's six keys of a check result. STU-CF-R3 adds ``rendered``, only for an org on
#: ``STUDIO_CODE_FIRST_ORGS`` (STU-LAND review P2.2): the routes pass ``folder=code_first_on(org)``.
_MAIN_KEYS = frozenset({"based_on", "entry", "compiler", "runtime", "ok", "errors"})
_KEYS = _MAIN_KEYS | {"rendered"}

#: The refusal of a body with a character that no person sees. The rule is
#: the rule behind ``packages_store.FILE_HIDDEN_TEXT``. It echoes no text.
CHECK_HIDDEN_TEXT = ("A check result holds a character that no person sees, such as a bidi "
                     "control, a zero-width space or a tag character. Nothing was stored.")
CHECK_BODY_OVER_CAP = ("The check result is too large. Send at most 20 errors. Nothing was "
                       "stored.")
#: The 422 of an entry that is not a screen of the current draft.
CHECK_NOT_A_SCREEN = ("entry must be the path of a screen of the draft, screens/<Name>.tsx or "
                      "screens/<name>/index.tsx. Nothing was stored.")
#: Main's words of the same 422, for an org off ``STUDIO_CODE_FIRST_ORGS`` (STU-LAND).
CHECK_NOT_A_FLAT_SCREEN = ("entry must be the path of a screen of the draft, screens/<Name>.tsx. "
                           "Nothing was stored.")
#: The 503 of a Redis fault. It names no key and no fault.
CHECK_UNAVAILABLE = "The check results cannot be read or stored now. Try again."


class CheckRefused(ValueError):
    """A body that is not a check result. The route answers 422. Nothing was
    stored. :attr:`path` names the field, never its value."""

    def __init__(self, path: str, message: str) -> None:
        super().__init__(message)
        self.path = path
        self.message = message


class CheckUnavailable(RuntimeError):
    """The tenant Redis failed. The route answers 503."""


@dataclass(frozen=True)
class ScreenCheck:
    """One result of one screen, after the checks of :func:`parse_check`."""

    based_on: str
    entry: str
    compiler: str
    runtime: str | None
    ok: bool
    errors: tuple[str, ...]
    #: STU-CF-R3. True when the screen mounted and painted in the browser of the author, with no runtime
    #: error before the first beat. None for a browser that sends no verdict: it never counts as a pass.
    rendered: bool | None = None

    def stored(self) -> dict[str, Any]:
        """The value of the hash field. The hash and the entry are in the key
        and the field, so the value holds neither."""
        out: dict[str, Any] = {"compiler": self.compiler, "runtime": self.runtime, "ok": self.ok,
                               "errors": list(self.errors)}
        if self.rendered is not None:
            out["rendered"] = self.rendered
        return out


def is_screen_path(path: object, *, folder: bool = True) -> bool:
    """True when *path* is ``screens/<Name>.tsx`` or ``screens/<name>/index.tsx``.
    With *folder* false (an org off ``STUDIO_CODE_FIRST_ORGS``), only main's flat shape."""
    shape = SCREEN_PATH if folder else FLAT_SCREEN_PATH
    return isinstance(path, str) and shape.fullmatch(path) is not None


def screen_paths(files: Mapping[str, Any], *, folder: bool = True) -> list[str]:
    """The screens of *files*, in sorted order. *folder* as :func:`is_screen_path`."""
    return sorted(p for p in files if is_screen_path(p, folder=folder))


def not_a_screen(folder: bool) -> str:
    """The words of the 422 of an entry that is not a screen, for the shapes of the org."""
    return CHECK_NOT_A_SCREEN if folder else CHECK_NOT_A_FLAT_SCREEN


def _hidden(body: Mapping[str, Any]) -> bool:
    """True when a string of *body* holds a hidden character (strict mode)."""
    values: list[Any] = [*body.keys(), *body.values()]
    errors = body.get("errors")
    if isinstance(errors, list):
        values.extend(errors)
    return any(hidden_problem(v, "$", strict=True) is not None
               for v in values if isinstance(v, str))


def parse_check(body: object, *, folder: bool = True) -> ScreenCheck:
    """The result of *body*, or :class:`CheckRefused`.

    The body holds the six keys ``based_on``, ``entry``, ``compiler``,
    ``runtime``, ``ok`` and ``errors``, and no other key. ``based_on`` is 64
    hexadecimal digits. ``entry`` is a screen path. ``compiler`` is a version
    token. ``runtime`` is a version token, or null when the page could not
    load the runtime asset (``ScreenCheck.runtime`` of G16b-2). ``ok`` is a
    boolean. ``errors`` is a list of at most :data:`MAX_CHECK_ERRORS`
    strings. ``ok: true`` holds no error, and ``ok: false`` holds one or
    more. ``rendered`` is optional (STU-CF-R3): true or false, and only with
    *folder* (an org on ``STUDIO_CODE_FIRST_ORGS``). Off, it is an unknown key, as on
    main. Each error is cut at :data:`CHECK_ERROR_CHARS`. A hidden character
    anywhere is refused first, before any other rule."""
    if not isinstance(body, Mapping):
        raise CheckRefused("$", "The check result is a JSON object.")
    if _hidden(body):
        raise CheckRefused("$", CHECK_HIDDEN_TEXT)
    extra = sorted(str(k) for k in body if k not in (_KEYS if folder else _MAIN_KEYS))
    if extra and not folder:
        raise CheckRefused("$", "The check result holds only based_on, entry, compiler, "
                                "runtime, ok and errors.")
    if extra:
        raise CheckRefused("$", "The check result holds only based_on, entry, compiler, "
                                "runtime, ok, errors and rendered.")
    based_on = body.get("based_on")
    if not isinstance(based_on, str) or not _HASH.fullmatch(based_on):
        raise CheckRefused("$.based_on", "based_on is the draft_files_sha256 of the read: 64 "
                                         "hexadecimal digits.")
    entry = body.get("entry")
    if not is_screen_path(entry, folder=folder):
        raise CheckRefused("$.entry", not_a_screen(folder))
    compiler = body.get("compiler")
    if not isinstance(compiler, str) or not VERSION_TOKEN.fullmatch(compiler):
        raise CheckRefused("$.compiler", "compiler is a short version token, such as "
                                         "esbuild-wasm@0.28.1.")
    runtime = body.get("runtime")
    if runtime is not None and (not isinstance(runtime, str)
                                or not VERSION_TOKEN.fullmatch(runtime)):
        raise CheckRefused("$.runtime", "runtime is a short version token, or null.")
    ok = body.get("ok")
    if not isinstance(ok, bool):
        raise CheckRefused("$.ok", "ok is true or false.")
    errors = body.get("errors")
    if not isinstance(errors, list) or not all(isinstance(e, str) for e in errors):
        raise CheckRefused("$.errors", "errors is a list of text.")
    if len(errors) > MAX_CHECK_ERRORS:
        raise CheckRefused("$.errors", f"errors holds at most {MAX_CHECK_ERRORS} lines.")
    rendered = body.get("rendered") if folder else None
    if rendered is not None and not isinstance(rendered, bool):
        raise CheckRefused("$.rendered", "rendered is true or false.")
    if ok and rendered is False:
        raise CheckRefused("$.rendered", "A result with ok true has painted, so rendered is not false.")
    if ok and errors:
        raise CheckRefused("$.errors", "A result with ok true holds no error.")
    if not ok and not errors:
        raise CheckRefused("$.errors", "A result with ok false holds one error or more.")
    return ScreenCheck(based_on=based_on, entry=str(entry), compiler=compiler, runtime=runtime,
                       ok=ok, errors=tuple(e[:CHECK_ERROR_CHARS] for e in errors),
                       rendered=rendered)


def _member_part(member: str) -> str:
    """The member part of the key: a hash of the address, as the slot of
    ``studio/skill_tests.py`` keys it. So no address sits in a key."""
    return hashlib.sha256(member.strip().lower().encode("utf-8")).hexdigest()[:24]


def _key(member: str, package_id: str, sha: str) -> Any:
    return redis_key(CHECK_NAMESPACE, _member_part(member), package_id, sha)


async def store_check(org: str, member: str, package_id: str, check: ScreenCheck) -> None:
    """Keep *check* in the hash of (org, member, package, ``check.based_on``),
    and start its life again. The caller has checked the owner, the code right,
    the hash and the entry. *org* is the session org, never request input. A
    Redis fault raises :class:`CheckUnavailable`."""
    value = json.dumps(check.stored(), ensure_ascii=False, separators=(",", ":"))
    try:
        with organization_scope(org):
            k = _key(member, package_id, check.based_on)
            pipe = get_tenant_redis().pipeline(transaction=True)
            pipe.hset(k, check.entry, value)
            pipe.expire(k, CHECK_SECONDS)
            await pipe.execute()
    except Exception as exc:  # fail closed, and name no key
        _log.warning("studio.screen_check.store_failed", error_type=type(exc).__name__)
        raise CheckUnavailable(CHECK_UNAVAILABLE) from None


def _result_of(raw: Any) -> dict[str, Any] | None:
    """One stored value as a result, or None for a value of another shape."""
    if isinstance(raw, bytes):
        raw = raw.decode("utf-8", errors="replace")
    try:
        value = json.loads(raw) if isinstance(raw, str) else None
    except ValueError:
        return None
    if not isinstance(value, dict) or not isinstance(value.get("ok"), bool):
        return None
    errors = value.get("errors")
    if not isinstance(errors, list) or not all(isinstance(e, str) for e in errors):
        return None
    rendered = value.get("rendered")
    return {"ok": value["ok"], "errors": errors[:MAX_CHECK_ERRORS],
            "compiler": value.get("compiler"), "runtime": value.get("runtime"),
            "rendered": rendered if isinstance(rendered, bool) else None}


async def read_checks(org: str, member: str, package_id: str, sha: str,
                      screens: list[str], *, folder: bool = True) -> dict[str, dict[str, Any]]:
    """The stored results of the hash *sha*, for each path of *screens* that
    has one. A field that is not a screen of the draft is left out. A Redis
    fault raises :class:`CheckUnavailable`. With *folder* false (an org off
    ``STUDIO_CODE_FIRST_ORGS``), a result holds main's four keys, with no ``rendered``."""
    try:
        with organization_scope(org):
            found = await get_tenant_redis().hgetall(_key(member, package_id, sha))
    except Exception as exc:
        _log.warning("studio.screen_check.read_failed", error_type=type(exc).__name__)
        raise CheckUnavailable(CHECK_UNAVAILABLE) from None
    out: dict[str, dict[str, Any]] = {}
    wanted = set(screens)
    for field, raw in (found or {}).items():
        name = field.decode("utf-8", errors="replace") if isinstance(field, bytes) else field
        if name not in wanted:
            continue
        result = _result_of(raw)
        if result is not None:
            if not folder:
                result.pop("rendered", None)
            out[name] = result
    return out
