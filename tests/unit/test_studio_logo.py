"""WS-STU STU-LOGO (task 5588) — the logo of a Studio app, the hermetic half.

Code: ``gateway/routes/studio/logo.py`` (the routes), ``gateway/studio/logo.py``
(the picture work), ``gateway/studio/logo_store.py`` (the one module that names
the table), ``acb_llm.routed.image_on_router`` (the one image client) and the
migration that adds ``studio_package_logos`` (675), found by its
CONTENT, never by number (R1).

**Acceptance.** The sizes are 256 and 64 px, square. An upload is checked before
it decodes. A generate checks the owner BEFORE it asks for a picture, so a
refused caller costs nothing. The Console body has no ``size`` and no
``response_format``. The manifest key is a 12-digit stamp and never a URL.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import io
import json
from collections.abc import AsyncIterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

pytest.importorskip("sqlalchemy")
from acb_auth import UserContext, UserRole, build_access
from acb_common import get_settings
from acb_common.studio_manifest import manifest_hash, validate_manifest
from fastapi import HTTPException
from gateway.routes.studio import logo as route
from gateway.routes.studio import packages
from gateway.studio import logo as pictures
from gateway.studio import logo_store
from PIL import Image

_ROOT = Path(__file__).resolve().parents[2]
_MIGRATION = next(
    p for p in sorted((_ROOT / "infra" / "postgres").glob("*.sql"))
    if "CREATE TABLE IF NOT EXISTS studio_package_logos" in p.read_text(encoding="utf-8"))

ORG = "00000000-0000-0000-0000-0000000000aa"
PID = "00000000-0000-0000-0000-0000000000bb"
ANA = "ana@example.test"
MANIFEST = {"studio": 1, "id": "purchases", "name": "Purchase tracker",
            "purpose": "Track purchase requests."}


def _image(size: tuple[int, int] = (400, 300), fmt: str = "PNG") -> bytes:
    out = io.BytesIO()
    Image.new("RGB", size, (200, 40, 40)).save(out, format=fmt)
    return out.getvalue()


# ── the picture work ───────────────────────────────────────────────────────


def test_a_logo_has_two_square_sizes_and_a_stamp() -> None:
    made = pictures.make_logo(_image())
    assert Image.open(io.BytesIO(made.png_256)).size == (256, 256)
    assert Image.open(io.BytesIO(made.png_64)).size == (64, 64)
    assert Image.open(io.BytesIO(made.png_256)).format == "PNG"
    assert len(made.stamp) == 12 and set(made.stamp) <= set("0123456789abcdef")
    assert pictures.make_logo(_image()).stamp == made.stamp


def test_a_jpeg_is_accepted_and_comes_out_as_png() -> None:
    made = pictures.make_logo(_image(fmt="JPEG"))
    assert Image.open(io.BytesIO(made.png_64)).format == "PNG"


@pytest.mark.parametrize("raw", [b"", b"not an image", _image((8, 8)), _image(fmt="GIF"),
                                 b"\x89PNG\r\n\x1a\n" + b"0" * 40])
def test_a_bad_image_is_refused_with_one_sentence(raw: bytes) -> None:
    with pytest.raises(pictures.LogoRefused) as exc:
        pictures.make_logo(raw)
    assert exc.value.args[0].endswith(".")


def test_an_image_over_the_byte_cap_is_refused_before_a_decode() -> None:
    with pytest.raises(pictures.LogoRefused, match="too large"):
        pictures.make_logo(b"x" * (pictures.MAX_UPLOAD_BYTES + 1))


def test_an_image_over_the_pixel_cap_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(pictures, "MAX_PIXELS", 1000)
    with pytest.raises(pictures.LogoRefused, match="too many pixels"):
        pictures.make_logo(_image())


def test_the_prompt_holds_the_house_style_and_a_capped_hint() -> None:
    prompt = pictures.logo_prompt("Support desk", "Answer tickets.", "blue " * 100)
    assert "no text" in prompt and "rounded square" in prompt
    assert "Support desk" in prompt and "Answer tickets." in prompt
    assert len(prompt) < 900


# ── the manifest key ───────────────────────────────────────────────────────


def test_the_logo_key_does_not_move_the_hash_of_the_draft() -> None:
    """A logo made after the plan card must not void the plan or a ``based_on``."""
    assert manifest_hash({**MANIFEST, "logo": "0123456789ab"}) == manifest_hash(MANIFEST)
    assert manifest_hash({**MANIFEST, "name": "Other"}) != manifest_hash(MANIFEST)


def test_the_manifest_key_is_a_stamp_and_never_a_url() -> None:
    assert validate_manifest({**MANIFEST, "logo": "0123456789ab"}) == []
    for bad in ("https://x.test/a.png", "data:image/png;base64,AAAA", "0123456789A", 5):
        assert validate_manifest({**MANIFEST, "logo": bad}), bad


# ── the image client ───────────────────────────────────────────────────────


def _b64() -> str:
    return base64.b64encode(_image()).decode()


def test_the_client_sends_no_size_and_reads_the_b64(monkeypatch: pytest.MonkeyPatch) -> None:
    from acb_auth import console_resolve
    from acb_llm import routed

    seen: list[dict[str, Any]] = []

    async def _fake(payload: dict[str, Any], **kw: Any) -> tuple[int, dict[str, Any]]:
        seen.append(payload)
        return 200, {"data": [{"b64_json": _b64()}]}

    monkeypatch.setattr(routed, "routing_is_on", lambda: True)
    monkeypatch.setattr(console_resolve, "images_on_console", _fake)
    out = asyncio.run(routed.image_on_router("a logo", source="studio"))
    assert out == _image()
    assert seen == [{"model": "tier-image", "prompt": "a logo", "n": 1}]


def test_the_client_names_the_member_of_the_session_to_the_console(
        monkeypatch: pytest.MonkeyPatch) -> None:
    """A route is no agent run. The session binds the member, and ``image_on_router`` reads it."""
    from acb_auth import console_resolve
    from acb_common import bind_run_context
    from acb_llm import routed

    seen: list[dict[str, Any]] = []

    async def _fake(payload: dict[str, Any], **kw: Any) -> tuple[int, dict[str, Any]]:
        seen.append(kw)
        return 200, {"data": [{"b64_json": _b64()}]}

    monkeypatch.setattr(routed, "routing_is_on", lambda: True)
    monkeypatch.setattr(console_resolve, "images_on_console", _fake)
    bind_run_context(user="ana@example.test", member_verified=True)
    asyncio.run(routed.image_on_router("a logo", source="studio"))
    assert seen[0]["member"] == "ana@example.test" and seen[0]["member_proven"] is True
    assert seen[0]["module_slug"] == "studio"


@pytest.mark.parametrize("body", [{}, {"data": []}, {"data": [{"url": "https://x.test/a.png"}]}])
def test_the_client_refuses_an_answer_with_no_b64(monkeypatch: pytest.MonkeyPatch,
                                                  body: dict[str, Any]) -> None:
    from acb_auth import console_resolve
    from acb_llm import routed

    async def _fake(payload: dict[str, Any], **kw: Any) -> tuple[int, dict[str, Any]]:
        return 200, body

    monkeypatch.setattr(routed, "routing_is_on", lambda: True)
    monkeypatch.setattr(console_resolve, "images_on_console", _fake)
    with pytest.raises(routed.RoutedRefusal):
        asyncio.run(routed.image_on_router("a logo"))


def test_the_client_passes_a_console_verdict(monkeypatch: pytest.MonkeyPatch) -> None:
    from acb_auth import console_resolve
    from acb_llm import routed

    async def _fake(payload: dict[str, Any], **kw: Any) -> tuple[int, dict[str, Any]]:
        return 402, {"detail": "Out of credits."}

    monkeypatch.setattr(routed, "routing_is_on", lambda: True)
    monkeypatch.setattr(console_resolve, "images_on_console", _fake)
    with pytest.raises(routed.RoutedRefusal) as exc:
        asyncio.run(routed.image_on_router("a logo"))
    assert exc.value.status == 402


# ── the routes ─────────────────────────────────────────────────────────────


def _user() -> UserContext:
    return UserContext(email=ANA, role=UserRole.EMPLOYEE, organization_id=ORG,
                       access=build_access(["feature:studio"]))


class _Req:
    """The body of a request, as ``request.stream()`` reads it."""

    def __init__(self, body: bytes = b"", headers: dict[str, str] | None = None) -> None:
        self._body = body
        self.headers = headers or {}

    async def stream(self) -> AsyncIterator[bytes]:
        yield self._body


@pytest.fixture
def world(monkeypatch: pytest.MonkeyPatch) -> SimpleNamespace:
    w = SimpleNamespace(trace=[], owner=True, saved=None, put=None, picture=_image(),
                        error=None, stored=None, reach=True, made=0, audits=[], logged=[])
    monkeypatch.setattr(get_settings(), "studio_orgs", ORG)
    monkeypatch.setattr(get_settings(), "studio_logo_orgs", ORG)  # STU-LAND (task 5554)
    route._last.clear()
    route._busy.clear()

    @contextlib.asynccontextmanager
    async def _session() -> AsyncIterator[object]:
        w.trace.append("session")
        yield object()

    package = SimpleNamespace(name="Purchase tracker", description="Track purchase requests.",
                              manifest=dict(MANIFEST))

    async def _get(db: Any, member: str, pid: str, *, for_update: bool = False) -> Any:
        w.trace.append("get")
        return package if w.owner else None

    async def _update(db: Any, member: str, pid: str, manifest: dict[str, Any], **kw: Any) -> Any:
        w.trace.append("update")
        w.saved = manifest
        return SimpleNamespace(manifest=manifest)

    async def _put(db: Any, member: str, **kw: Any) -> None:
        w.trace.append("put")
        w.put = kw

    async def _read(db: Any, *, package_id: str) -> Any:
        w.trace.append("read")
        return w.stored

    async def _reach(db: Any, member: str, org: Any, pid: str) -> Any:
        w.trace.append("reach")
        return object() if w.reach else None

    async def _image_call(prompt: str, *, source: str | None = None) -> bytes:
        w.trace.append("image")
        w.prompt = prompt
        if w.error:
            raise w.error
        return w.picture

    async def _lock(db: Any, member: str) -> None:
        w.trace.append("lock")
        assert member == ANA

    async def _count(db: Any, member: str) -> int:
        w.trace.append("count")
        assert member == ANA
        return w.made

    async def _audit(db: Any, **kw: Any) -> None:
        w.trace.append("audit")
        w.audits.append(kw)

    class _Log:
        def warning(self, event: str, **kw: Any) -> None:
            w.logged.append((event, kw))

    from acb_llm import routed

    async def _no_bounds(_db: Any) -> None:
        """STU-ISO-1. The fake session takes no statement."""

    monkeypatch.setattr(route, "_tenant_session", _session)
    monkeypatch.setattr(packages, "_tenant_session", _session)
    monkeypatch.setattr(route.store, "bound_writes", _no_bounds)
    monkeypatch.setattr(route.logo_store, "lock_generates", _lock)
    monkeypatch.setattr(route.logo_store, "generates_today", _count)
    monkeypatch.setattr(route, "record_app_audit_in", _audit)
    monkeypatch.setattr(route, "_log", _Log())
    monkeypatch.setattr(route.store, "get_package", _get)
    monkeypatch.setattr(route.store, "update_manifest", _update)
    monkeypatch.setattr(route.logo_store, "put_logo", _put)
    monkeypatch.setattr(route.logo_store, "read_logo", _read)
    monkeypatch.setattr(route, "reach_package", _reach)
    monkeypatch.setattr(routed, "image_on_router", _image_call)
    return w


def _run(coro: Any) -> tuple[int, Any]:
    try:
        return 200, asyncio.run(coro)
    except HTTPException as exc:
        return exc.status_code, exc.detail


def _generate(body: dict[str, Any] | None = None) -> tuple[int, Any]:
    raw = json.dumps(body).encode() if body is not None else b""
    return _run(route.generate_logo(PID, _Req(raw), user=_user()))


def test_a_generate_keeps_the_logo_and_the_stamp(world: SimpleNamespace) -> None:
    status, out = _generate({"hint": "a basket"})
    assert status == 200
    assert world.trace.index("image") > world.trace.index("get")
    assert world.trace.index("image") < world.trace.index("update") < world.trace.index("put")
    assert world.saved["logo"] == world.put["stamp"] == out["logo"]
    assert out["manifest_hash"] == manifest_hash(world.saved)
    assert world.put["source"] == "generated"
    assert "a basket" in world.prompt
    assert Image.open(io.BytesIO(world.put["png_64"])).size == (64, 64)


def test_a_caller_who_is_not_the_owner_costs_no_picture(world: SimpleNamespace) -> None:
    world.owner = False
    assert _generate({}) == (404, "Not found")
    assert "image" not in world.trace


def test_the_switch_off_is_404_with_no_session(world: SimpleNamespace,
                                               monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    assert _generate({}) == (404, "Not found")
    assert _run(route.get_logo(PID, _Req(), user=_user())) == (404, "Not found")
    assert world.trace == []


@pytest.mark.parametrize("listed", ["", "22222222-2222-2222-2222-222222222222"])
def test_the_logo_flag_off_is_404_and_costs_no_picture(world: SimpleNamespace,
                                                       monkeypatch: pytest.MonkeyPatch,
                                                       listed: str) -> None:
    """STU-LAND (task 5554). STUDIO_LOGO_ORGS is empty by default, and each route of an org off
    it answers the one 404 body, with no session and no picture. Mutation: gate the routes on
    ``studio_allowed`` alone -> a picture -> red."""
    monkeypatch.setattr(get_settings(), "studio_logo_orgs", listed)
    assert _generate({"hint": "a basket"}) == (404, "Not found")
    assert _run(route.get_logo(PID, _Req(), user=_user())) == (404, "Not found")
    assert world.trace == []
    from gateway.routes.studio import flags

    assert flags.logo_allowed(ORG) is False
    monkeypatch.setattr(get_settings(), "studio_logo_orgs", "*")
    assert flags.logo_allowed(ORG) is True and flags.logo_allowed(None) is False
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    assert flags.logo_allowed(ORG) is False, "the logo flag needs STUDIO_ORGS too"


def test_a_bad_id_is_404(world: SimpleNamespace) -> None:
    assert _run(route.generate_logo("x", _Req(b"{}"), user=_user())) == (404, "Not found")


def test_a_second_generate_inside_the_cooldown_is_429(world: SimpleNamespace) -> None:
    assert _generate({})[0] == 200
    status, detail = _generate({})
    assert status == 429 and detail["code"] == "logo_busy"
    assert world.trace.count("image") == 1


def test_a_refused_picture_stores_nothing_and_frees_the_cooldown(world: SimpleNamespace) -> None:
    from acb_llm.routed import RoutedRefusal

    world.error = RoutedRefusal(402, "{'reason': 'insufficient_credits', 'top_up': '/billing'}")
    status, detail = _generate({})
    assert status == 402 and detail == {"code": "logo_refused", "message": route.CREDITS_TEXT}
    assert "update" not in world.trace and "put" not in world.trace
    world.error = None
    assert _generate({})[0] == 200


#: PR 4187 review P1-1. What the Console really sends for each status, as
#: ``routed._refusal`` turns its ``detail`` into text, and the words that the
#: member must see. Mutation: show ``exc.detail`` again -> red.
_CONSOLE_REFUSALS = [
    (402, "{'reason': 'insufficient_credits', 'top_up': 'https://console.test/billing'}", 402,
     route.CREDITS_TEXT),
    (400, "no binding for tier 'tier-image' and task 'image'", 400, route.NO_PICTURE),
    (403, "{'reason': 'model_not_allowed'}", 403, route.NO_PICTURE),
    (502, "The picture service returned no image.", 502, route.NO_PICTURE),
    (409, "a status that the route does not name", 502, route.NO_PICTURE),
]


@pytest.mark.parametrize(("status", "raw", "shown", "words"), _CONSOLE_REFUSALS)
def test_a_refusal_shows_the_words_of_its_status_and_logs_the_console_text(
        world: SimpleNamespace, status: int, raw: str, shown: int, words: str) -> None:
    from acb_llm.routed import RoutedRefusal

    world.error = RoutedRefusal(status, raw)
    got_status, detail = _generate({})
    assert (got_status, detail) == (shown, {"code": "logo_refused", "message": words})
    assert raw not in json.dumps(detail)
    assert world.logged == [("studio.logo_refused", {"router_status": status, "router_detail": raw})]


def test_the_credit_words_are_the_words_that_the_menu_test_draws() -> None:
    """``LogoMenu.test.tsx`` uses the bodies that this route really sends."""
    menu = (_ROOT / "workbench" / "control_plane" / "src" / "components" / "studio"
            / "LogoMenu.test.tsx").read_text(encoding="utf-8")
    assert route.CREDITS_TEXT in menu and route.NO_PICTURE in menu


def test_an_outage_is_502_and_keeps_the_cooldown(world: SimpleNamespace) -> None:
    """PR 4187 review P2-2. After an outage or a timeout the Console can have billed a
    picture, so a retry inside the cooldown is 429 and buys nothing. Mutation: pop the
    cooldown on an outage -> a second picture -> red."""
    from acb_auth.console_resolve import ConsoleRouterUnavailable

    world.error = ConsoleRouterUnavailable("timed out")
    assert _generate({}) == (502, {"code": "logo_unavailable", "message": route.NO_PICTURE})
    assert "put" not in world.trace
    world.error = None
    status, detail = _generate({})
    assert status == 429 and detail["code"] == "logo_busy"
    assert world.trace.count("image") == 1
    assert world.logged == [("studio.logo_unavailable", {"error_type": "ConsoleRouterUnavailable"})]


def test_a_generate_in_flight_holds_the_slot_past_the_cooldown(world: SimpleNamespace) -> None:
    """A picture can take minutes, longer than the cooldown. While one runs, a second
    generate of the package is 429. Mutation: drop the busy test -> red."""
    slot = route._cooldown(ORG, PID)
    route._last[slot] = -1e9  # the cooldown alone has run out
    with pytest.raises(HTTPException) as exc:
        route._cooldown(ORG, PID)
    assert exc.value.status_code == 429
    route._release(slot, billed=False)
    assert route._cooldown(ORG, PID) == slot


def test_the_daily_cap_of_a_member_is_429_and_buys_nothing(world: SimpleNamespace) -> None:
    """PR 4187 review P2-2. A member makes at most DAILY_GENERATE_CAP logos in 24 h,
    counted from the app_audit rows. Over it: 429, no row and no picture, and the
    cooldown is free. Under it: one row with the op, BEFORE the picture call.
    Mutation: count after the call, or write the row after it -> red."""
    world.made = route.DAILY_GENERATE_CAP
    status, detail = _generate({})
    assert status == 429 and detail["code"] == "logo_daily_cap"
    assert str(route.DAILY_GENERATE_CAP) in detail["message"]
    assert "image" not in world.trace and world.audits == []
    world.made = route.DAILY_GENERATE_CAP - 1
    assert _generate({})[0] == 200
    assert (world.trace.index("lock") < world.trace.index("count") < world.trace.index("audit")
            < world.trace.index("image"))
    assert world.trace[world.trace.index("audit") + 1] == "image"  # no session opens before the call
    assert world.audits == [{"app_id": PID, "user_email": ANA, "kind": "action",
                             "detail": {"op": route.GENERATE_OP}}]


def test_the_cap_counts_the_org_the_member_the_op_and_the_time_only() -> None:
    """PR 4187 re-review P2-1. The count names no package, so a delete and a new package do not
    start the cap again. The lock key names the bound tenant and the member, never an argument
    org (R5). Mutation: join the count to ``apps`` -> red."""
    sql = " ".join(logo_store._GENERATES_SQL.split())
    assert "apps" not in sql and "app_id" not in sql
    for part in ("organization_id = CAST(NULLIF(current_setting('app.tenant_id', true), '') AS uuid)",
                 "kind = 'action'", "detail->>'op' = 'package.logo.generate'", "lower(user_email) = :me",
                 "at > now() - interval '24 hours'"):
        assert part in sql, part
    lock = " ".join(logo_store._LOCK_SQL.split())
    assert lock.startswith("SELECT pg_advisory_xact_lock(hashtextextended(")
    assert "current_setting('app.tenant_id', true)" in lock and ":me" in lock and ":org" not in lock


def test_an_upload_counts_no_generate(world: SimpleNamespace) -> None:
    status, _ = _run(route.upload_logo(PID, _Req(_image()), user=_user()))
    assert status == 200 and "count" not in world.trace and "lock" not in world.trace
    assert world.audits == []


def test_the_image_bound_outlasts_the_console_worst_case() -> None:
    """PR 4187 review P2-2. The client waits longer than the Console can take, so it never
    gives up on a picture that the Console then bills. The three numbers come from the
    Console code. Mutation: set the bound to 180 s -> red."""
    import re

    from acb_auth import console_resolve

    console = _ROOT / "apps" / "services" / "customer_console" / "customer_console"
    router_src = (console / "router.py").read_text(encoding="utf-8")
    steps = int(re.search(r"^MAX_CHAIN_ATTEMPTS = (\d+)", router_src, re.M).group(1))
    main_src = (console / "main.py").read_text(encoding="utf-8")
    door = main_src[main_src.index("def images_generations("):]
    door = door[:door.index("\n@app.")]
    step = int(re.search(r'"timeout": (\d+)', door).group(1))
    retries = int(re.search(r'"num_retries": (\d+)', door).group(1))
    assert (steps, step, retries) == (console_resolve.CONSOLE_IMAGE_STEPS,
                                      int(console_resolve.CONSOLE_IMAGE_STEP_SECONDS),
                                      console_resolve.CONSOLE_IMAGE_TRIES_PER_STEP - 1)
    worst = steps * (retries + 1) * step
    assert worst < console_resolve.IMAGES_TIMEOUT_SECONDS
    bff = (_ROOT / "workbench" / "control_plane" / "src" / "app" / "api" / "studio" / "[[...path]]"
           / "route.ts").read_text(encoding="utf-8")
    wait = int(re.search(r'isPicturePost\(path\) \? ([\d_]+) :', bff).group(1).replace("_", ""))
    assert wait / 1000 > console_resolve.IMAGES_TIMEOUT_SECONDS, "the BFF waits longer than the gateway"


def test_a_save_keeps_the_stored_stamp_and_a_copy_takes_it() -> None:
    """PR 4187 review P2-1. ``_keep_logo`` is the one rule of the stamp."""
    from gateway.studio import packages_store as store

    stored = {**MANIFEST, "logo": "0123456789ab"}
    plain = dict(MANIFEST)
    assert store._keep_logo(plain, stored) == stored
    assert store._keep_logo(plain, MANIFEST) is plain
    other = {**MANIFEST, "logo": "abcdefabcdef"}
    assert store._keep_logo(other, stored) is other
    assert store._keep_logo(other, stored, stored_wins=True) == stored
    assert store._keep_logo(plain, stored, stored_wins=True) == stored


def test_a_picture_that_is_no_image_stores_nothing(world: SimpleNamespace) -> None:
    world.picture = b"not an image"
    status, _ = _generate({})
    assert status == 422 and "put" not in world.trace


def test_a_hint_that_is_not_text_is_422(world: SimpleNamespace) -> None:
    assert _generate({"hint": 5})[0] == 422
    assert "image" not in world.trace


def test_an_upload_keeps_two_sizes(world: SimpleNamespace) -> None:
    status, out = _run(route.upload_logo(PID, _Req(_image((500, 500))), user=_user()))
    assert status == 200 and out["source"] == "uploaded"
    assert "image" not in world.trace
    assert world.put["source"] == "uploaded"


def test_an_upload_over_the_cap_is_413_and_a_bad_file_is_422(world: SimpleNamespace) -> None:
    big = _Req(b"x" * (pictures.MAX_UPLOAD_BYTES + 1))
    assert _run(route.upload_logo(PID, big, user=_user()))[0] == 413
    assert _run(route.upload_logo(PID, _Req(b"hello"), user=_user()))[0] == 422
    assert "put" not in world.trace


def test_a_non_owner_upload_is_404(world: SimpleNamespace) -> None:
    world.owner = False
    assert _run(route.upload_logo(PID, _Req(_image()), user=_user())) == (404, "Not found")


def test_a_read_serves_the_size_with_an_etag(world: SimpleNamespace) -> None:
    made = pictures.make_logo(_image())
    world.stored = logo_store.LogoRow(made.stamp, made.png_256, made.png_64, "generated")
    resp = asyncio.run(route.get_logo(PID, _Req(), size="64", user=_user()))
    assert resp.status_code == 200 and resp.media_type == "image/png"
    assert resp.body == made.png_64
    assert resp.headers["etag"] == f'"{made.stamp}-64"'
    again = asyncio.run(route.get_logo(
        PID, _Req(headers={"if-none-match": resp.headers["etag"]}), size="64", user=_user()))
    assert again.status_code == 304


def test_a_read_with_no_logo_a_bad_size_or_no_reach_is_404(world: SimpleNamespace) -> None:
    assert _run(route.get_logo(PID, _Req(), user=_user())) == (404, "Not found")
    assert _run(route.get_logo(PID, _Req(), size="999", user=_user())) == (404, "Not found")
    world.reach = False
    assert _run(route.get_logo(PID, _Req(), user=_user())) == (404, "Not found")


# ── the table ──────────────────────────────────────────────────────────────


def test_the_migration_is_expand_only_and_tenant_scoped() -> None:
    sql = _MIGRATION.read_text(encoding="utf-8")
    assert "FORCE  ROW LEVEL SECURITY" in sql and "WITH CHECK" in sql
    assert "NULLIF(current_setting('app.tenant_id', true), '')::uuid" in sql
    assert "FOREIGN KEY (organization_id, package_id)" in sql
    assert "DROP TABLE" not in sql and "RENAME" not in sql
    policies = (_ROOT / "infra/postgres/generated/04_policies.sql").read_text(encoding="utf-8")
    assert "ALTER TABLE studio_package_logos FORCE  ROW LEVEL SECURITY" in policies
    # PR 4187 re-review P2-1: the partial index of the daily cap names the op of the count, as a literal.
    index = " ".join(sql[sql.index("CREATE INDEX IF NOT EXISTS app_audit_logo_generates"):].split())
    assert index.startswith("CREATE INDEX IF NOT EXISTS app_audit_logo_generates ON app_audit "
                            f"(at) WHERE detail->>'op' = '{logo_store.GENERATE_OP}';")
    assert "organization_id" not in index, "a numbered migration adds no app_audit.organization_id"
    assert f"detail->>'op' = '{logo_store.GENERATE_OP}'" in logo_store._GENERATES_SQL


def test_one_module_runs_sql_on_the_table() -> None:
    named = []
    for path in (_ROOT / "apps/services/gateway/gateway").rglob("*.py"):
        if "studio_package_logos" in path.read_text(encoding="utf-8"):
            named.append(path.name)
    assert named == ["logo_store.py"]
