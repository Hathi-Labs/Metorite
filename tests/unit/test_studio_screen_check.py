"""WS-STU G16c-1 (task 4902): the check routes of the draft screens, the hermetic half.

Spec: ``project-docs/specs/ai_studio_rows/G16.md``, "G16c design",
acceptance 1 to 5. Code: ``PUT`` and ``GET /studio/packages/{id}/files/check``
in ``gateway/routes/studio/packages.py``, and the store
``gateway/studio/screen_checks.py``. The R8 half, on a real database and a
real Redis, is ``test_studio_screen_check_r8.py``.

The REAL Studio router runs. The draft read (``store.get_draft_files``), the
feature read and the session are fakes. The tenant Redis is an in-memory
fake behind the real key builder, so each key carries the bound org.

The fences (R7), each with its mutation. Each ran red, and the code came
back after each:

* ``test_a_good_result_is_stored_under_the_hash_of_the_draft``. Mutation:
  store with no ``expire`` -> no TTL -> red.
* ``test_a_bad_body_is_422_and_stores_nothing``. Mutation: drop the
  ``MAX_CHECK_ERRORS`` rule -> 21 errors store -> red.
* ``test_a_hidden_character_is_422_and_stores_nothing``. Mutation: drop
  ``_hidden`` -> red.
* ``test_only_the_owner_stores``. Mutation: skip the ``found is None`` test
  of ``_checked_draft`` -> red.
* ``test_a_code_refusal_is_403_and_stores_nothing``. Mutation: drop the
  ``refusal`` test -> a paused member stores -> red.
* ``test_a_stale_based_on_is_409_and_stores_nothing``. Mutation: drop the
  hash compare -> red.
"""
from __future__ import annotations

import json
import uuid
from types import SimpleNamespace
from typing import Any

import pytest
from acb_auth import UserContext, UserRole, build_access, get_current_user
from acb_common import get_settings
from fastapi import FastAPI
from fastapi.testclient import TestClient
from gateway.routes.studio import packages as routes
from gateway.routes.studio.actions import router as studio_router
from gateway.studio import packages_store as store
from gateway.studio import screen_checks

MEMBER = "jane@acme.test"
OTHER = "omar@acme.test"
ORG = "11111111-1111-1111-1111-111111111111"
PID = str(uuid.uuid4())
APP = "export default function App() {\n  return null\n}\n"
FILES = {"screens/Visits.tsx": APP, "screens/Pay.tsx": APP, "lib/util.ts": "export {}\n"}
SHA = "a" * 64
ZWSP = chr(0x200B)
RLO = chr(0x202E)


class FakeRedis:
    """The tenant client, in memory. It keeps the wire key, so a test sees
    the org prefix."""

    def __init__(self) -> None:
        self.hashes: dict[str, dict[str, str]] = {}
        self.ttl: dict[str, int] = {}
        self.fail = False

    def pipeline(self, transaction: bool = False) -> FakeRedis._Pipe:
        assert transaction is True
        return FakeRedis._Pipe(self)

    async def hgetall(self, k: Any) -> dict[str, str]:
        if self.fail:
            raise ConnectionError("down")
        return dict(self.hashes.get(k.value, {}))

    class _Pipe:
        def __init__(self, r: FakeRedis) -> None:
            self.r, self.ops = r, []

        def hset(self, k: Any, field: str, value: str) -> Any:
            self.ops.append(("hset", k.value, field, value))
            return self

        def expire(self, k: Any, seconds: int) -> Any:
            self.ops.append(("expire", k.value, seconds))
            return self

        async def execute(self) -> list[Any]:
            if self.r.fail:
                raise ConnectionError("down")
            for op in self.ops:
                if op[0] == "hset":
                    self.r.hashes.setdefault(op[1], {})[op[2]] = op[3]
                else:
                    self.r.ttl[op[1]] = op[2]
            return [True] * len(self.ops)


@pytest.fixture
def api(monkeypatch) -> SimpleNamespace:
    """The real router. ``draft`` is what the store read answers for each
    member: a DraftFiles or None (not the owner)."""
    redis = FakeRedis()
    state: dict[str, Any] = {
        "draft": {MEMBER: store.DraftFiles(files=dict(FILES), sha256=SHA, refusal=None)},
        "held": [], "sessions": 0,
    }

    async def _held(user: UserContext) -> bool | None:
        state["held"].append(user.email)
        return True

    class _Session:
        async def __aenter__(self) -> Any:
            state["sessions"] += 1
            return SimpleNamespace()

        async def __aexit__(self, *a: Any) -> bool:
            return False

    async def _read(db: Any, member: str, pid: str, *, studio_held: bool | None) -> Any:
        assert studio_held is True and pid == PID
        return state["draft"].get(member)

    monkeypatch.setattr(routes, "_studio_held", _held)
    monkeypatch.setattr(routes, "_tenant_session", lambda: _Session())
    monkeypatch.setattr(routes.store, "get_draft_files", _read)
    monkeypatch.setattr(screen_checks, "get_tenant_redis", lambda: redis)
    monkeypatch.setattr(get_settings(), "studio_orgs", ORG)

    def client(email: str = MEMBER) -> TestClient:
        app = FastAPI()
        app.include_router(studio_router)
        app.dependency_overrides[get_current_user] = lambda: UserContext(
            email=email, role=UserRole.EMPLOYEE, organization_id=ORG,
            access=build_access(["feature:studio"]))
        return TestClient(app, raise_server_exceptions=False)

    return SimpleNamespace(redis=redis, state=state, client=client)


def _body(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {"based_on": SHA, "entry": "screens/Pay.tsx",
                            "compiler": "esbuild-wasm@0.28.1", "runtime": "r1", "ok": False,
                            "errors": ["screens/Pay.tsx:3:9 Expected ';'"]}
    body.update(over)
    return body


def _url(pid: str = PID) -> str:
    return f"/studio/packages/{pid}/files/check"


def _key() -> str:
    who = screen_checks._member_part(MEMBER)
    return f"cc:{ORG}:{screen_checks.CHECK_NAMESPACE}:{who}:{PID}:{SHA}"


def test_a_good_result_is_stored_under_the_hash_of_the_draft(api: SimpleNamespace) -> None:
    """Acceptance 1 and 6, the hermetic half: one hash of entry to result,
    under a key of the org, the member, the package and the hash, with a TTL
    of 7200 s. The value holds no hash and no entry."""
    resp = api.client().put(_url(), json=_body(errors=["e" * 400]))
    assert resp.status_code == 200, resp.text
    assert resp.json() == {"based_on": SHA, "entry": "screens/Pay.tsx", "ok": False}
    assert list(api.redis.hashes) == [_key()]
    stored = json.loads(api.redis.hashes[_key()]["screens/Pay.tsx"])
    assert stored == {"compiler": "esbuild-wasm@0.28.1", "runtime": "r1", "ok": False,
                      "errors": ["e" * screen_checks.CHECK_ERROR_CHARS]}
    assert api.redis.ttl[_key()] == screen_checks.CHECK_SECONDS == 7200
    assert MEMBER not in _key()
    ok = api.client().put(_url(), json=_body(entry="screens/Visits.tsx", ok=True, errors=[],
                                             runtime=None))
    assert ok.status_code == 200, ok.text
    got = api.client().get(_url())
    assert got.status_code == 200
    assert got.json()["based_on"] == SHA
    assert got.json()["screens"] == ["screens/Pay.tsx", "screens/Visits.tsx"]
    assert set(got.json()["results"]) == {"screens/Pay.tsx", "screens/Visits.tsx"}
    assert got.json()["results"]["screens/Visits.tsx"]["ok"] is True


@pytest.mark.parametrize("over", [
    {"based_on": "abc"},
    {"based_on": None},
    {"entry": "lib/util.ts"},
    {"entry": "screens/a/B.tsx"},
    {"entry": "modules/pay/main.py"},
    {"compiler": "esbuild wasm"},
    {"compiler": ""},
    {"compiler": "x" * 65},
    {"runtime": "r 1"},
    {"runtime": 3},
    {"ok": "yes"},
    {"errors": "boom"},
    {"errors": [1]},
    {"errors": [f"e{i}" for i in range(21)]},
    {"ok": True},
    {"ok": False, "errors": []},
    {"extra": 1},
])
def test_a_bad_body_is_422_and_stores_nothing(api: SimpleNamespace, over: dict[str, Any]) -> None:
    """Acceptance 1: at most 20 errors, a screen path, a short version token
    and the six keys. Each refusal stores nothing and reads no draft."""
    resp = api.client().put(_url(), json=_body(**over))
    assert resp.status_code == 422, (over, resp.text)
    assert api.redis.hashes == {} and api.state["sessions"] == 0


def test_an_entry_that_is_not_a_screen_of_the_draft_is_422(api: SimpleNamespace) -> None:
    resp = api.client().put(_url(), json=_body(entry="screens/Gone.tsx"))
    assert resp.status_code == 422 and api.redis.hashes == {}


def test_a_body_past_16_kib_is_413_and_stores_nothing(api: SimpleNamespace) -> None:
    raw = json.dumps(_body(errors=["e" * 300] * 20, compiler="c" * 64)).encode()
    pad = b" " * (screen_checks.MAX_CHECK_BODY_BYTES + 1 - len(raw))
    resp = api.client().put(_url(), content=raw + pad,
                            headers={"content-type": "application/json"})
    assert resp.status_code == 413
    assert api.redis.hashes == {} and api.state["sessions"] == 0
    assert api.client().put(_url(), content=raw).status_code == 200


@pytest.mark.parametrize("over", [
    {"errors": [f"screens/Pay.tsx:1:1 x{ZWSP}y"]},
    {"errors": [f"a{RLO}b"]},
    {"compiler": f"esbuild{ZWSP}"},
    {"entry": f"screens/Pay{chr(0x200D)}.tsx"},
    {"errors": ["ok", f"if (a{chr(0x200D)}b)"]},
])
def test_a_hidden_character_is_422_and_stores_nothing(api: SimpleNamespace,
                                                      over: dict[str, Any]) -> None:
    """Acceptance 5. The strict rule of the draft files: a bidi control, a
    zero-width character, and a joiner next to an ASCII letter."""
    resp = api.client().put(_url(), json=_body(**over))
    assert resp.status_code == 422, resp.text
    assert screen_checks.CHECK_HIDDEN_TEXT in resp.text
    assert api.redis.hashes == {} and api.state["sessions"] == 0


def test_only_the_owner_stores(api: SimpleNamespace, monkeypatch) -> None:
    """Acceptance 2: each other caller gets the one 404 body of the files
    read. An org outside STUDIO_ORGS gets 404 first, with no session."""
    for method in ("put", "get"):
        call = getattr(api.client(OTHER), method)
        resp = call(_url(), json=_body()) if method == "put" else call(_url())
        assert resp.status_code == 404 and resp.json() == {"detail": routes.NOT_FOUND}
    assert api.client().put(_url("not-a-uuid"), json=_body()).status_code == 404
    assert api.redis.hashes == {}
    sessions = api.state["sessions"]
    monkeypatch.setattr(get_settings(), "studio_orgs", "")
    assert api.client().put(_url(), json=_body()).status_code == 404
    assert api.client().get(_url()).status_code == 404
    assert api.state["sessions"] == sessions and api.redis.hashes == {}


@pytest.mark.parametrize("code", ["code_off", "code_paused"])
def test_a_code_refusal_is_403_and_stores_nothing(api: SimpleNamespace, code: str) -> None:
    """Acceptance 3. A fault of the pause read reaches here as ``code_off``
    (``code_right.code_refusal``), so it stores nothing too."""
    api.state["draft"][MEMBER] = store.DraftFiles(files=dict(FILES), sha256=SHA, refusal=code)
    resp = api.client().put(_url(), json=_body())
    assert resp.status_code == 403 and resp.json()["detail"]["code"] == code
    got = api.client().get(_url())
    assert got.status_code == 403 and got.json()["detail"]["code"] == code
    assert api.redis.hashes == {}


def test_a_stale_based_on_is_409_and_stores_nothing(api: SimpleNamespace) -> None:
    """Acceptance 4, and a draft with no files (no hash)."""
    resp = api.client().put(_url(), json=_body(based_on="b" * 64))
    assert resp.status_code == 409 and resp.json()["detail"]["code"] == "draft_changed"
    api.state["draft"][MEMBER] = store.DraftFiles(files={}, sha256=None, refusal=None)
    resp = api.client().put(_url(), json=_body())
    assert resp.status_code == 409
    assert api.redis.hashes == {}


def test_the_read_answers_the_current_hash_only(api: SimpleNamespace) -> None:
    """Acceptance 7, the hermetic half: a result of an old hash never shows,
    and a field that is not a screen of the draft never shows."""
    assert api.client().put(_url(), json=_body()).status_code == 200
    api.redis.hashes[_key()]["lib/util.ts"] = json.dumps({"ok": True, "errors": []})
    got = api.client().get(_url()).json()
    assert list(got["results"]) == ["screens/Pay.tsx"]
    api.state["draft"][MEMBER] = store.DraftFiles(files=dict(FILES), sha256="c" * 64,
                                                  refusal=None)
    got = api.client().get(_url()).json()
    assert got == {"based_on": "c" * 64, "screens": ["screens/Pay.tsx", "screens/Visits.tsx"],
                   "results": {}}


def test_a_redis_fault_is_503_and_names_no_key(api: SimpleNamespace) -> None:
    api.redis.fail = True
    put = api.client().put(_url(), json=_body())
    got = api.client().get(_url())
    assert put.status_code == 503 and got.status_code == 503
    assert PID not in put.text and PID not in got.text and ORG not in got.text


def test_the_routes_never_compile() -> None:
    """D202.4: the gateway names no compiler and no compile route here."""
    import inspect

    src = inspect.getsource(screen_checks) + inspect.getsource(routes._checked_draft)
    for word in ("esbuild", "subprocess", "/artifacts/compile", "tsc"):
        assert word not in src.replace("esbuild-wasm@0.28.1", ""), word


# ── STU-LAND (task 5554), item 8 of the verifier: the folder screen is for a code-first org ─────────


@pytest.mark.parametrize("on", [True, False])
def test_the_folder_screen_shape_is_for_a_code_first_org_only(api: SimpleNamespace, monkeypatch, on: bool) -> None:
    """Off STUDIO_CODE_FIRST_ORGS the check routes keep main's one shape, screens/<Name>.tsx: the read lists
    no folder screen, and a PUT of one is 422 with main's words. On the flag both shapes work. Mutation:
    drop ``folder=`` from either route -> red."""
    folder_files = {**FILES, "screens/stock/index.tsx": "export default () => null;\n"}
    api.state["draft"][MEMBER] = store.DraftFiles(files=folder_files, sha256=SHA, refusal=None)
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", ORG if on else "")
    read = api.client().get(_url())
    assert read.status_code == 200
    assert ("screens/stock/index.tsx" in read.json()["screens"]) is on, read.json()
    put = api.client().put(_url(), json=_body(entry="screens/stock/index.tsx", ok=True, errors=[]))
    if on:
        assert put.status_code == 200, put.text
    else:
        assert put.status_code == 422 and api.redis.hashes == {}
        assert put.json()["detail"]["message"] == (
            "entry must be the path of a screen of the draft, screens/<Name>.tsx. Nothing was stored.")


def test_main_words_of_the_flat_screen_refusal() -> None:
    assert screen_checks.not_a_screen(False) == screen_checks.CHECK_NOT_A_FLAT_SCREEN
    assert screen_checks.is_screen_path("screens/a/index.tsx") is True
    assert screen_checks.is_screen_path("screens/a/index.tsx", folder=False) is False
    assert screen_checks.is_screen_path("screens/A.tsx", folder=False) is True



@pytest.mark.parametrize("on", [True, False])
def test_the_render_verdict_is_for_a_code_first_org_only(api: SimpleNamespace, monkeypatch, on: bool) -> None:
    """STU-LAND review P2.2. Off STUDIO_CODE_FIRST_ORGS a check result keeps main's six keys: a PUT with
    ``rendered`` is 422 with main's words, and the read gives main's four keys of a result, also for a
    result that a code-first browser stored before a flip. On the flag the verdict is stored and read.
    Mutation: drop ``folder`` from the key set of ``parse_check`` or from ``read_checks`` -> red."""
    api.state["draft"][MEMBER] = store.DraftFiles(files=FILES, sha256=SHA, refusal=None)
    painted = {**_body(entry="screens/Visits.tsx", ok=True, errors=[]), "rendered": True}
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", "")
    off = api.client().put(_url(), json=painted)
    assert off.status_code == 422 and api.redis.hashes == {}
    assert off.json()["detail"]["message"] == ("The check result holds only based_on, entry, compiler, "
                                               "runtime, ok and errors.")
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", ORG)
    assert api.client().put(_url(), json=painted).status_code == 200
    monkeypatch.setattr(get_settings(), "studio_code_first_orgs", ORG if on else "")
    result = api.client().get(_url()).json()["results"]["screens/Visits.tsx"]
    if on:
        assert result["rendered"] is True
    else:
        assert set(result) == {"ok", "errors", "compiler", "runtime"}, result
