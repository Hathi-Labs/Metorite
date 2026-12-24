"""The catalog ingest against a real Console database (WS-STU PUB-2a-4, task 5601).

Spec: ``project-docs/specs/app_store.md`` §6.1, §6.2, §6.2a and §6.3. Code:
``customer_console/app_releases.py`` and
``infra/customer_console/041_app_release_catalog.sql``.

⚠️ **R8, and a fake would agree with anything.** The subjects are a
transaction that rolls back, an advisory lock that two connections share, a
primary key that decides a race and a JSON audit query. So this suite skips
LOUDLY without a server, and ``tests/fences.json`` names it in ``must_run``.

1. The golden release enters as ``staged``, with one audit row.
2. Each refusal writes one audit row and no version. A sync that reads the
   same bad release again writes no second row.
3. A replay writes nothing, and reads only ``release.json``.
4. A second source cannot take a slug. A version never changes.
5. No unsigned release enters from a source that declares a key.
6. An exception of a check or of the reader leaves no part of a version.
   One bad release never stops the others.
7. Two connections that sync one source at the same time stage one version.
8. The ladder applies two times.

Run::

    eval "$(bash scripts/dev_db.sh --export)"
    uv run pytest tests/unit/test_app_release_ingest_r8.py
"""

from __future__ import annotations

import base64
import hashlib
import io
import json
import os
import threading
import time
import uuid
import zipfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

import pytest

pytest.importorskip("cryptography")

from acb_common import app_release as ar
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
from customer_console import app_releases as cr
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from tests.unit import _r8_lists as r8_lists
from tests.unit._customer_console_ladder import apply_ladder

_URL = os.environ.get("CUSTOMER_CONSOLE_DATABASE_URL", "").strip()

pytestmark = pytest.mark.skipif(
    not _URL,
    reason=(
        "CUSTOMER_CONSOLE_DATABASE_URL unset — R8 requires a REAL Postgres. "
        "A skip here is not a pass; CI must set it."
    ),
)

_ROOT = Path(__file__).resolve().parents[2]
_GOLDEN = _ROOT / "tests" / "fixtures" / "app_release"
_TODAY = date(2026, 12, 8)
_REPO = "Hathi-Labs/aroh-apps"
#: The TEST key of ``make_golden.py``. It signs nothing real.
_KEY = Ed25519PrivateKey.from_private_bytes(
    hashlib.sha256(b"metorite app release golden test key").digest())
_OTHER_KEY = Ed25519PrivateKey.from_private_bytes(hashlib.sha256(b"another test key").digest())


def _public(key: Ed25519PrivateKey) -> str:
    raw = key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)
    return base64.b64encode(raw).decode("ascii")


# --- the fixtures ------------------------------------------------------------


@pytest.fixture(scope="module", autouse=True)
def _schema() -> None:
    eng = create_engine(_URL, future=True)
    with eng.begin() as conn:
        apply_ladder(conn)
    eng.dispose()


@pytest.fixture
def db() -> Engine:
    eng = create_engine(_URL, future=True, pool_size=4)
    yield eng
    eng.dispose()


def _source(db: Engine, *, proof_type: str = "publisher_key", key: str | None = None,
            tier: str = "aroh", publisher: str = "aroh", app_root: str = "apps/{slug}",
            active: bool = True) -> tuple[int, int]:
    """A new source row. Answers its id and its repository id."""
    repository_id = uuid.uuid4().int >> 80
    if proof_type == "publisher_key" and key is None:
        key = _public(_KEY)
    with db.begin() as conn:
        sid = conn.execute(
            text(
                "INSERT INTO app_release_source (repository_id, tier, publisher, proof_type, "
                "public_key, app_root, active, created_by) VALUES (:rid, :tier, :pub, :proof, "
                ":key, :root, :active, 'test') RETURNING id"
            ),
            {"rid": repository_id, "tier": tier, "pub": publisher, "proof": proof_type,
             "key": key, "root": app_root, "active": active},
        ).scalar_one()
    return sid, repository_id


@dataclass
class Built:
    tag: str
    assets: dict[str, bytes]
    commit: str
    tree: dict[str, str]


def _zip(files: Mapping[str, bytes]) -> bytes:
    """The recipe of ``make_golden.py``."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            zf.writestr(info, files[name])
    return buf.getvalue()


def _build(slug: str, version: str = "1.0.0", *, files: Mapping[str, bytes | None] = (),
           release: Mapping[str, Any] = (), key: Ed25519PrivateKey | None = _KEY,
           commit: str | None = None, root: str = "apps/{slug}") -> Built:
    """A release of the golden folder with the slug *slug*, signed by *key*.
    *files* changes or (with None) drops a file of the folder. *release*
    changes a field of ``release.json``."""
    base = _GOLDEN / "folder"
    folder = {p.relative_to(base).as_posix(): p.read_bytes() for p in base.rglob("*")
              if p.is_file()}
    app = json.loads(folder["app.json"])
    app["id"] = slug
    folder["app.json"] = (json.dumps(app, indent=2) + "\n").encode()
    listing = json.loads(folder["listing.json"])
    listing["version"] = version
    folder["listing.json"] = (json.dumps(listing, indent=2) + "\n").encode()
    for path, body in dict(files).items():
        if body is None:
            folder.pop(path, None)
        else:
            folder[path] = body
    data = _zip(folder)
    commit = commit or uuid.uuid4().hex + uuid.uuid4().hex[:8]
    doc: dict[str, Any] = {
        "format": 1, "slug": slug, "version": version, "zip": ar.zip_name(slug, version),
        "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "kit": listing["kit"],
        "changelog": listing["changelog"], "licence": listing["licence"],
        "publisher": listing["publisher"], "repository": _REPO, "commit": commit,
        "proof": ({"type": "publisher_key", "key_id": ar.key_id(_public(key))}
                  if key is not None else {"type": "none"}),
    }
    doc.update(dict(release))
    release_bytes = (json.dumps(doc, indent=2) + "\n").encode()
    assets = {ar.zip_name(slug, version): data, ar.RELEASE_FILE: release_bytes}
    if key is not None:
        assets[ar.SIGNATURE_FILE] = base64.b64encode(key.sign(release_bytes)) + b"\n"
    prefix = root.format(slug=slug) + "/" if root else ""
    tree = {f"{prefix}{p}": ar.blob_sha1(b) for p, b in folder.items()}
    return Built(f"{slug}@{version}", assets, commit, tree)


def _reader(repository_id: int, *built: Built, **kwargs: Any) -> cr.InMemoryReleaseReader:
    reader = cr.InMemoryReleaseReader(repository_id=repository_id, full_name=_REPO, **kwargs)
    for b in built:
        reader.add_release(b.tag, b.assets, commit=b.commit, tree=b.tree)
    return reader


def _slug() -> str:
    return f"t{uuid.uuid4().hex[:12]}"


def _sync(db: Engine, sid: int, reader: cr.ReleaseReader) -> cr.SyncResult:
    return cr.sync_source(db, sid, reader, today=_TODAY)


def _versions(db: Engine, slug: str) -> list[Any]:
    with db.connect() as conn:
        return conn.execute(
            text("SELECT * FROM app_release_version WHERE slug = :slug ORDER BY id"),
            {"slug": slug}).all()


def _audit(db: Engine, sid: int, action: str | None = None) -> list[Any]:
    with db.connect() as conn:
        return conn.execute(
            text(
                "SELECT organization_id, actor, action, detail FROM control_audit "
                "WHERE actor = :actor AND detail->>'source_id' = :sid "
                "AND (CAST(:action AS text) IS NULL OR action = :action) ORDER BY created_at, id"
            ),
            {"actor": cr.ACTOR, "sid": str(sid), "action": action}).all()


def _only_refusal(db: Engine, sid: int, slug: str, code: str) -> dict[str, Any]:
    assert _versions(db, slug) == []
    rows = _audit(db, sid)
    assert [r.action for r in rows] == [cr.ACTION_REFUSED], rows
    assert rows[0].organization_id is None
    detail = rows[0].detail
    assert detail["reason"] == code
    return detail


# --- 1. the happy path -------------------------------------------------------


def test_the_golden_release_enters_as_staged(db: Engine) -> None:
    golden = json.loads((_GOLDEN / "source.json").read_text(encoding="utf-8"))
    assets = {p.name: p.read_bytes() for p in (_GOLDEN / "assets").iterdir()}
    with db.begin() as conn:
        # The golden slug is one name for each run of this suite.
        conn.execute(text("DELETE FROM app_release_version WHERE slug = 'hello-visits'"))
        conn.execute(text("DELETE FROM app_release_slug WHERE slug = 'hello-visits'"))
    sid, rid = _source(db, key=golden["source"]["public_key"])
    reader = cr.InMemoryReleaseReader(repository_id=rid, full_name=_REPO)
    commit = json.loads(assets["release.json"])["commit"]
    reader.add_release(golden["tag"], assets, commit=commit, tree=golden["tree"])

    result = _sync(db, sid, reader)

    assert result.outcome == "synced"
    assert [o.outcome for o in result.releases] == ["staged"], result
    (row,) = _versions(db, "hello-visits")
    release = json.loads(assets["release.json"])
    assert row.state == "staged"
    assert (row.version, row.source_id, row.tag) == ("1.0.0", sid, "hello-visits@1.0.0")
    assert row.sha256 == release["sha256"] and row.size == release["size"]
    assert bytes(row.zip) == assets["hello-visits-1.0.0.zip"]
    assert bytes(row.release_json) == assets["release.json"]
    assert row.commit_sha == commit and row.key_id == release["proof"]["key_id"]
    assert row.kit_version == "1" and row.deprecated == []
    assert "object:visit" in row.components
    with db.connect() as conn:
        owner = conn.execute(text("SELECT source_id FROM app_release_slug "
                                  "WHERE slug = 'hello-visits'")).scalar()
    assert owner == sid
    (audit,) = _audit(db, sid)
    assert (audit.organization_id, audit.actor, audit.action) == (
        None, "system:app-release-sync", "app_release.staged")
    assert audit.detail["version_id"] == row.id and audit.detail["slug"] == "hello-visits"


def test_a_source_with_no_key_stages_an_unsigned_release(db: Engine) -> None:
    slug = _slug()
    sid, rid = _source(db, proof_type="none")
    result = _sync(db, sid, _reader(rid, _build(slug, key=None)))
    assert [o.outcome for o in result.releases] == ["staged"]
    assert _versions(db, slug)[0].key_id is None


# --- 2. each refusal ---------------------------------------------------------


def _bad_sig(b: Built) -> Built:
    b.assets[ar.SIGNATURE_FILE] = base64.b64encode(_OTHER_KEY.sign(b.assets[ar.RELEASE_FILE]))
    return b


def _short_sig(b: Built) -> Built:
    b.assets[ar.SIGNATURE_FILE] = b"AAAA\n"
    return b


def _no_sig(b: Built) -> Built:
    del b.assets[ar.SIGNATURE_FILE]
    return b


def _extra_asset(b: Built) -> Built:
    b.assets["notes.txt"] = b"hello"
    return b


def _changed_zip(b: Built) -> Built:
    name = next(n for n in b.assets if n.endswith(".zip"))
    data = bytearray(b.assets[name])
    data[-30] ^= 1
    b.assets[name] = bytes(data)
    return b


def _big_release(b: Built) -> Built:
    b.assets[ar.RELEASE_FILE] = b" " * (ar.MAX_RELEASE_BYTES + 100)
    return b


def _bad_tree(b: Built) -> Built:
    path = next(p for p in b.tree if p.endswith("app.json"))
    b.tree[path] = "0" * 40
    return b


def _bad_tag(b: Built) -> Built:
    b.tag = "Not A Tag"
    return b


_CASES: dict[str, tuple[Callable[[Built], Built], dict[str, Any]]] = {
    "tag_invalid": (_bad_tag, {}),
    "asset_missing": (_no_sig, {}),
    "asset_unexpected": (_extra_asset, {}),
    "signature_invalid": (_bad_sig, {}),
    "signature_malformed": (_short_sig, {}),
    "sha256_mismatch": (_changed_zip, {}),
    "release_too_large": (_big_release, {}),
    "commit_mismatch": (_bad_tree, {}),
}


@pytest.mark.parametrize("code", sorted(_CASES))
def test_each_refusal_writes_one_audit_row_and_no_version(db: Engine, code: str) -> None:
    slug = _slug()
    sid, rid = _source(db)
    change, _ = _CASES[code]
    built = change(_build(slug))
    reader = _reader(rid, built)

    result = _sync(db, sid, reader)

    assert [(o.outcome, o.reason) for o in result.releases] == [("refused", code)]
    detail = _only_refusal(db, sid, slug, code)
    assert detail["tag_sha256"] == hashlib.sha256(built.tag.encode()).hexdigest()
    # The row holds no text of the release: no tag, and the slug only when
    # the tag has a legal shape.
    assert "tag" not in detail
    assert ("slug" in detail) == (code != "tag_invalid")
    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM app_release_slug WHERE slug = :s"),
                            {"s": slug}).scalar() == 0

    again = _sync(db, sid, reader)
    assert [(o.outcome, o.reason) for o in again.releases] == [("refused", code)]
    assert len(_audit(db, sid)) == 1, "a repeated sync writes no second row"


def test_a_tag_that_names_another_commit_is_refused(db: Engine) -> None:
    slug = _slug()
    sid, rid = _source(db)
    built = _build(slug)
    reader = cr.InMemoryReleaseReader(repository_id=rid, full_name=_REPO)
    reader.add_release(built.tag, built.assets, commit="f" * 40, tree=built.tree)
    reader.trees[built.commit] = built.tree
    result = _sync(db, sid, reader)
    assert result.releases[0].reason == "tag_moved"
    _only_refusal(db, sid, slug, "tag_moved")
    assert reader.calls.get("tree", 0) == 0, "no zip and no tree read after the refusal"


def test_a_commit_outside_the_default_branch_is_refused(db: Engine) -> None:
    slug = _slug()
    sid, rid = _source(db)
    built = _build(slug)
    reader = cr.InMemoryReleaseReader(repository_id=rid, full_name=_REPO)
    reader.add_release(built.tag, built.assets, commit=built.commit, tree=built.tree,
                       on_default_branch=False)
    result = _sync(db, sid, reader)
    assert result.releases[0].reason == "commit_not_default"
    _only_refusal(db, sid, slug, "commit_not_default")


def test_a_renamed_repository_keeps_no_trust_through_its_old_name(db: Engine) -> None:
    """The reader gives the current name of the id. A release that names the
    old name is refused."""
    slug = _slug()
    sid, rid = _source(db)
    reader = _reader(rid, _build(slug))
    reader.full_name = "Hathi-Labs/renamed"
    assert _sync(db, sid, reader).releases[0].reason == "repository_mismatch"
    _only_refusal(db, sid, slug, "repository_mismatch")


def test_a_bad_signature_reads_no_zip(db: Engine) -> None:
    slug = _slug()
    sid, rid = _source(db)
    reader = _reader(rid, _bad_sig(_build(slug)))
    _sync(db, sid, reader)
    assert reader.calls["read_asset"] == 2  # release.json and the signature
    assert "tree" not in reader.calls


# --- 3. the replay -----------------------------------------------------------


def test_a_replay_writes_nothing_and_reads_only_release_json(db: Engine) -> None:
    slug = _slug()
    sid, rid = _source(db)
    built = _build(slug)
    _sync(db, sid, _reader(rid, built))
    before = _audit(db, sid)

    reader = _reader(rid, built)
    result = _sync(db, sid, reader)

    assert [o.outcome for o in result.releases] == ["unchanged"]
    assert len(_versions(db, slug)) == 1
    assert _audit(db, sid) == before
    assert reader.calls["read_asset"] == 1 and "tree" not in reader.calls


def test_a_version_never_changes(db: Engine) -> None:
    slug = _slug()
    sid, rid = _source(db)
    _sync(db, sid, _reader(rid, _build(slug)))
    changed = _build(slug, files={"AGENTS.md": b"# Another text\n"})

    result = _sync(db, sid, _reader(rid, changed))

    assert result.releases[0].reason == "version_changed"
    (row,) = _versions(db, slug)
    assert row.sha256 != hashlib.sha256(changed.assets[ar.zip_name(slug, "1.0.0")]).hexdigest()
    assert [r.action for r in _audit(db, sid)] == [cr.ACTION_STAGED, cr.ACTION_REFUSED]


def test_a_higher_version_enters_and_a_lower_one_does_not(db: Engine) -> None:
    slug = _slug()
    sid, rid = _source(db)
    _sync(db, sid, _reader(rid, _build(slug, "1.1.0")))
    result = _sync(db, sid, _reader(rid, _build(slug, "1.0.0"), _build(slug, "1.2.0")))
    assert [(o.outcome, o.reason) for o in result.releases] == [
        ("refused", "version_not_higher"), ("staged", None)]
    assert [r.version for r in _versions(db, slug)] == ["1.1.0", "1.2.0"]


# --- 4. the slug owner -------------------------------------------------------


def test_a_second_source_cannot_take_a_slug(db: Engine) -> None:
    slug = _slug()
    sid_a, rid_a = _source(db)
    sid_b, rid_b = _source(db)
    _sync(db, sid_a, _reader(rid_a, _build(slug)))

    reader_b = _reader(rid_b, _build(slug, "2.0.0"))
    result = _sync(db, sid_b, reader_b)

    assert [(o.outcome, o.reason) for o in result.releases] == [("refused", "slug_owned")]
    assert [r.source_id for r in _versions(db, slug)] == [sid_a]
    assert "read_asset" not in reader_b.calls, "the owner check comes before any read"
    assert [r.detail["reason"] for r in _audit(db, sid_b)] == ["slug_owned"]


def test_two_sources_that_race_for_one_slug_give_it_to_one(db: Engine) -> None:
    """The second source waits on the primary key of the first, then reads
    the owner that the first wrote."""
    slug = _slug()
    sources = [_source(db), _source(db)]
    results: dict[int, cr.SyncResult] = {}

    def run(sid: int, rid: int) -> None:
        results[sid] = _sync(db, sid, _reader(rid, _build(slug)))

    threads = [threading.Thread(target=run, args=s) for s in sources]
    for t in threads:
        t.start()
    for t in threads:
        t.join(60)
    outcomes = sorted(r.releases[0].outcome for r in results.values())
    assert outcomes == ["refused", "staged"]
    assert len(_versions(db, slug)) == 1


def test_a_slug_taken_during_the_read_is_refused_not_unchanged(db: Engine) -> None:
    """Source A stages the slug while source B reads ``release.json``. B
    then sees the version of A. It must not answer ``unchanged``."""
    slug = _slug()
    (sid_a, rid_a), (sid_b, rid_b) = _source(db), _source(db)
    built = _build(slug)
    done: list[cr.SyncResult] = []

    def stage_a() -> None:
        if not done:
            done.append(_sync(db, sid_a, _reader(rid_a, built)))

    result = _sync(db, sid_b, _reader(rid_b, built, before_read=stage_a))
    assert done[0].releases[0].outcome == "staged"
    assert [(o.outcome, o.reason) for o in result.releases] == [("refused", "slug_owned")]
    assert [r.source_id for r in _versions(db, slug)] == [sid_a]


# --- 5. the proof ------------------------------------------------------------


def test_no_unsigned_release_enters_from_a_source_with_a_key(db: Engine) -> None:
    slug = _slug()
    sid, rid = _source(db)
    result = _sync(db, sid, _reader(rid, _build(slug, key=None)))
    assert result.releases[0].reason == "proof_mismatch"
    _only_refusal(db, sid, slug, "proof_mismatch")


def test_a_release_signed_by_another_key_is_refused(db: Engine) -> None:
    """The key id of the release names the other key, so the source check
    refuses it before the signature check."""
    slug = _slug()
    sid, rid = _source(db)
    result = _sync(db, sid, _reader(rid, _build(slug, key=_OTHER_KEY)))
    assert result.releases[0].reason == "proof_mismatch"


def test_an_attestation_source_is_refused_once(db: Engine) -> None:
    sid, rid = _source(db, proof_type="github_attestation")
    reader = _reader(rid, _build(_slug()))
    for _ in range(2):
        result = _sync(db, sid, reader)
        assert (result.outcome, result.reason) == ("refused", "proof_unsupported")
    rows = _audit(db, sid)
    assert [r.detail["reason"] for r in rows] == ["proof_unsupported"]
    assert rows[0].detail["tag_sha256"] is None
    assert "list_releases" not in reader.calls


def test_a_stopped_source_reads_nothing(db: Engine) -> None:
    sid, rid = _source(db, active=False)
    reader = _reader(rid, _build(_slug()))
    assert _sync(db, sid, reader).outcome == "stopped"
    assert reader.calls == {} and _audit(db, sid) == []


# --- 6. the errors -----------------------------------------------------------


def test_a_reader_error_writes_nothing_and_the_next_release_enters(db: Engine) -> None:
    bad, good = _slug(), _slug()
    sid, rid = _source(db)
    broken = _build(bad)
    reader = _reader(rid, broken, _build(good))
    real_tree = reader.tree

    def tree(repository_id: int, commit: str) -> Mapping[str, str]:
        if commit == broken.commit:
            raise TimeoutError("GitHub did not answer")
        return real_tree(repository_id, commit)

    reader.tree = tree  # type: ignore[method-assign]
    result = _sync(db, sid, reader)

    outcomes = {o.tag: (o.outcome, o.reason) for o in result.releases}
    assert outcomes == {broken.tag: ("error", "TimeoutError"),
                        f"{good}@1.0.0": ("staged", None)}
    assert _versions(db, bad) == [] and len(_versions(db, good)) == 1
    assert [r.action for r in _audit(db, sid)] == [cr.ACTION_STAGED]


def test_an_error_on_a_lower_version_holds_back_the_higher_one(db: Engine) -> None:
    """Review of 08781497e2, P2: an error on x@1.0.0 must not let x@1.1.0
    stage first, or the next sync refuses 1.0.0 as not higher."""
    slug = _slug()
    sid, rid = _source(db)
    low, high = _build(slug, "1.0.0"), _build(slug, "1.1.0")
    reader = _reader(rid, low, high)
    real_tree = reader.tree
    fail = {"on": True}

    def tree(repository_id: int, commit: str) -> Mapping[str, str]:
        if fail["on"] and commit == low.commit:
            raise TimeoutError("GitHub did not answer")
        return real_tree(repository_id, commit)

    reader.tree = tree  # type: ignore[method-assign]
    first = _sync(db, sid, reader)
    assert {o.tag: (o.outcome, o.reason) for o in first.releases} == {
        low.tag: ("error", "TimeoutError"), high.tag: ("error", "slug_waits")}
    assert _versions(db, slug) == []
    fail["on"] = False
    second = _sync(db, sid, reader)
    assert [o.outcome for o in second.releases] == ["staged", "staged"]
    assert len(_versions(db, slug)) == 2


def test_a_lock_wait_below_one_is_refused(db: Engine) -> None:
    """Review of 08781497e2, P2: a ``lock_timeout`` of 0 waits for ever."""
    sid, rid = _source(db)
    with pytest.raises(ValueError):
        cr.sync_source(db, sid, _reader(rid), today=_TODAY, lock_wait_ms=0)


def test_an_error_after_the_version_write_leaves_no_part_of_it(db: Engine,
                                                              monkeypatch: Any) -> None:
    """The staged audit row fails after the slug row and the version row.
    The write transaction takes all three back."""
    slug = _slug()
    sid, rid = _source(db)
    real = cr._audit

    def audit(conn: Any, action: str, detail: Mapping[str, Any]) -> None:
        if action == cr.ACTION_STAGED:
            raise RuntimeError("the audit write failed")
        real(conn, action, detail)

    monkeypatch.setattr(cr, "_audit", audit)
    result = _sync(db, sid, _reader(rid, _build(slug)))

    assert result.releases[0].outcome == "error"
    assert _versions(db, slug) == []
    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM app_release_slug WHERE slug = :s"),
                            {"s": slug}).scalar() == 0
    assert _audit(db, sid) == []


def test_an_error_of_a_check_writes_nothing(db: Engine, monkeypatch: Any) -> None:
    slug = _slug()
    sid, rid = _source(db)

    def broken(**_: Any) -> Any:
        raise KeyError("a bug in a check")

    monkeypatch.setattr(cr.ar, "check_release", broken)
    result = _sync(db, sid, _reader(rid, _build(slug)))
    assert (result.releases[0].outcome, result.releases[0].reason) == ("error", "KeyError")
    assert _versions(db, slug) == [] and _audit(db, sid) == []


def test_a_reader_that_fails_at_the_list_writes_nothing(db: Engine) -> None:
    sid, rid = _source(db)
    reader = _reader(rid, _build(_slug()), fail={"list_releases": ConnectionError()})
    result = _sync(db, sid, reader)
    assert (result.outcome, result.reason) == ("error", "ConnectionError")
    assert _audit(db, sid) == []


# --- 7. two connections on one source ---------------------------------------


def _lock_waiters(db: Engine) -> int:
    with db.connect() as conn:
        return conn.execute(text(
            "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted "
            "AND database = (SELECT oid FROM pg_database WHERE datname = current_database())"
        )).scalar_one()


def test_two_connections_on_one_source_stage_one_version(db: Engine) -> None:
    slug = _slug()
    sid, rid = _source(db)
    built = _build(slug)
    inside = threading.Event()
    go = threading.Event()

    def hold() -> None:
        if not inside.is_set():
            inside.set()
            assert go.wait(30)

    first = _reader(rid, built, before_read=hold)
    second = _reader(rid, built)
    results: dict[str, cr.SyncResult] = {}
    a = threading.Thread(target=lambda: results.__setitem__("a", _sync(db, sid, first)))
    b = threading.Thread(target=lambda: results.__setitem__("b", _sync(db, sid, second)))
    a.start()
    assert inside.wait(30), "the first run holds the lock and reads"
    b.start()
    deadline = time.monotonic() + 30
    while _lock_waiters(db) == 0:
        assert time.monotonic() < deadline, "the second run never waited on the lock"
        time.sleep(0.05)
    assert "read_asset" not in second.calls, "the second run reads nothing while it waits"
    go.set()
    a.join(60)
    b.join(60)

    assert results["a"].releases[0].outcome == "staged"
    assert results["b"].releases[0].outcome == "unchanged"
    assert len(_versions(db, slug)) == 1
    assert [r.action for r in _audit(db, sid)] == [cr.ACTION_STAGED]


# --- 8. the ladder and the table rules ----------------------------------------


def test_the_ladder_applies_two_times(db: Engine) -> None:
    for _ in range(2):
        with db.begin() as conn:
            apply_ladder(conn)
    with db.connect() as conn:
        tables = conn.execute(text(
            "SELECT count(*) FROM information_schema.tables WHERE table_name IN "
            "('app_release_source', 'app_release_slug', 'app_release_version')"
        )).scalar()
    assert tables == 3


def test_the_state_admits_staged_only(db: Engine) -> None:
    from sqlalchemy.exc import IntegrityError

    slug = _slug()
    sid, rid = _source(db)
    _sync(db, sid, _reader(rid, _build(slug)))
    with pytest.raises(IntegrityError), db.begin() as conn:
        conn.execute(text("UPDATE app_release_version SET state = 'available' WHERE slug = :s"),
                     {"s": slug})


def test_the_slug_owner_is_a_primary_key(db: Engine) -> None:
    from sqlalchemy.exc import IntegrityError

    slug = _slug()
    sid_a, _ = _source(db)
    sid_b, _ = _source(db)
    with db.begin() as conn:
        conn.execute(text("INSERT INTO app_release_slug (slug, source_id) VALUES (:s, :id)"),
                     {"s": slug, "id": sid_a})
    with pytest.raises(IntegrityError), db.begin() as conn:
        conn.execute(text("INSERT INTO app_release_slug (slug, source_id) VALUES (:s, :id)"),
                     {"s": slug, "id": sid_b})


# --- 9. fix round 1: short transactions, order, caps and trust ---------------


def test_no_transaction_is_open_while_the_reader_reads(db: Engine) -> None:
    """Each read of the reader runs outside a database transaction. So a
    slow GitHub holds no row lock, no table lock and no slug row."""
    name = f"pub2a4-{uuid.uuid4().hex[:8]}"
    eng = create_engine(_URL, future=True, connect_args={"application_name": name})
    sid, rid = _source(db)
    open_at_read: list[int] = []

    def probe() -> None:
        with db.connect() as conn:
            open_at_read.append(conn.execute(text(
                "SELECT count(*) FROM pg_stat_activity "
                "WHERE application_name = :n AND xact_start IS NOT NULL "
                "AND datname = current_database()"), {"n": name}).scalar())

    reader = _reader(rid, _build(_slug()), _build(_slug()), before_read=probe)
    try:
        result = cr.sync_source(eng, sid, reader, today=_TODAY)
    finally:
        eng.dispose()
    assert [o.outcome for o in result.releases] == ["staged", "staged"]
    assert open_at_read and set(open_at_read) == {0}, open_at_read


class _Stop(BaseException):
    """A crash that no ``except Exception`` takes."""


def test_a_crash_keeps_each_release_that_was_done_and_frees_the_lock(db: Engine) -> None:
    first, second = _slug(), _slug()
    sid, rid = _source(db)
    one, two = _build(first, "1.0.0"), _build(second, "1.1.0")
    reader = _reader(rid, one, two)
    real_tree = reader.tree

    def tree(repository_id: int, commit: str) -> Mapping[str, str]:
        if commit == two.commit:
            raise _Stop
        return real_tree(repository_id, commit)

    reader.tree = tree  # type: ignore[method-assign]
    with pytest.raises(_Stop):
        _sync(db, sid, reader)
    assert len(_versions(db, first)) == 1, "the release before the crash stays"
    assert _versions(db, second) == []
    with db.begin() as conn:
        key = {"k": cr.lock_key(sid)}
        assert conn.execute(text("SELECT pg_try_advisory_lock(hashtext(:k))"), key).scalar()
        conn.execute(text("SELECT pg_advisory_unlock(hashtext(:k))"), key)


def test_a_run_that_waits_too_long_for_the_source_is_busy(db: Engine) -> None:
    sid, rid = _source(db)
    built = _build(_slug())
    inside, go = threading.Event(), threading.Event()

    def hold() -> None:
        if not inside.is_set():
            inside.set()
            go.wait(30)

    results: dict[str, cr.SyncResult] = {}
    first = threading.Thread(
        target=lambda: results.__setitem__("a", _sync(db, sid, _reader(rid, built,
                                                                        before_read=hold))))
    first.start()
    try:
        assert inside.wait(30)
        second = _reader(rid, built)
        busy = cr.sync_source(db, sid, second, today=_TODAY, lock_wait_ms=200)
    finally:
        go.set()
        first.join(60)
    assert busy.outcome == "busy" and second.calls == {}
    assert results["a"].releases[0].outcome == "staged"


def test_releases_enter_in_ascending_version_order(db: Engine) -> None:
    """GitHub lists the newest release first. The ingest sorts by version,
    so 1.1.0 is not lost behind 1.2.0. A bad tag comes last."""
    slug = _slug()
    sid, rid = _source(db)
    reader = _reader(rid, _build(slug, "1.1.0"), _bad_tag(_build(_slug())),
                     _build(slug, "1.2.0"))
    assert reader.list_releases(rid)[0].tag == f"{slug}@1.2.0"
    result = _sync(db, sid, reader)
    assert [(o.tag, o.outcome) for o in result.releases] == [
        (f"{slug}@1.1.0", "staged"), (f"{slug}@1.2.0", "staged"), ("Not A Tag", "refused")]
    assert [r.version for r in _versions(db, slug)] == ["1.1.0", "1.2.0"]


def test_a_repository_of_one_app_owns_one_slug(db: Engine) -> None:
    first, second = _slug(), _slug()
    sid, rid = _source(db, app_root="")
    result = _sync(db, sid, _reader(rid, _build(first, root=""),
                                    _build(second, "1.1.0", root="")))
    assert [(o.outcome, o.reason) for o in result.releases] == [
        ("staged", None), ("refused", "source_one_app")]
    assert _versions(db, second) == []
    again = _sync(db, sid, _reader(rid, _build(first, "1.2.0", root="")))
    assert [o.outcome for o in again.releases] == ["staged"], "its own slug still rises"


def test_a_repository_of_many_apps_owns_many_slugs(db: Engine) -> None:
    sid, rid = _source(db)
    result = _sync(db, sid, _reader(rid, _build(_slug()), _build(_slug(), "1.1.0")))
    assert [o.outcome for o in result.releases] == ["staged", "staged"]


def test_the_refusal_rows_of_one_sync_are_capped(db: Engine) -> None:
    sid, rid = _source(db)
    reader = cr.InMemoryReleaseReader(repository_id=rid, full_name=_REPO)
    for i in range(25):
        reader.add_release(f"Bad tag {i}", {}, commit="0" * 40)
    assert cr.MAX_REFUSALS_PER_SYNC == 20

    def counts() -> tuple[int, int]:
        rows = _audit(db, sid)
        return (sum(r.action == cr.ACTION_REFUSED for r in rows),
                sum(r.action == cr.ACTION_CAPPED for r in rows))

    _sync(db, sid, reader)
    assert counts() == (20, 1)
    assert _audit(db, sid, cr.ACTION_CAPPED)[0].detail["suppressed"] == 5
    _sync(db, sid, reader)
    assert counts() == (25, 1), "the next sync writes the rest, and no second summary"
    _sync(db, sid, reader)
    assert counts() == (25, 1)


def test_control_audit_has_the_index_of_the_dedup(db: Engine) -> None:
    with db.connect() as conn:
        definition = conn.execute(text(
            "SELECT indexdef FROM pg_indexes WHERE tablename = 'control_audit' "
            "AND indexname = 'control_audit_app_release_idx'")).scalar()
    assert definition is not None and "WHERE" in definition


def test_a_sync_reads_the_newest_releases_only(db: Engine) -> None:
    slug = _slug()
    sid, rid = _source(db)
    reader = cr.InMemoryReleaseReader(repository_id=rid, full_name=_REPO)
    for i in range(55):
        built = _no_sig(_build(slug, f"1.0.{i}"))
        reader.add_release(built.tag, built.assets, commit=built.commit)
    assert cr.MAX_RELEASES_PER_SYNC == 50
    result = _sync(db, sid, reader)
    assert result.skipped == 5
    assert [o.tag for o in result.releases] == [f"{slug}@1.0.{i}" for i in range(5, 55)]
    assert {o.reason for o in result.releases} == {"asset_missing"}


def test_a_final_refusal_reads_no_zip_again(db: Engine) -> None:
    """``listing_mismatch`` follows from the bytes of ``release.json`` and
    of the zip it pins. The next sync reads only ``release.json``."""
    slug = _slug()
    sid, rid = _source(db)
    built = _build(slug, release={"changelog": "Another text."})
    assert _sync(db, sid, _reader(rid, built)).releases[0].reason == "listing_mismatch"
    reader = _reader(rid, built)
    again = _sync(db, sid, reader)
    assert [(o.outcome, o.reason) for o in again.releases] == [("refused", "listing_mismatch")]
    assert reader.calls["read_asset"] == 1 and "tree" not in reader.calls
    assert len(_audit(db, sid)) == 1


def test_a_transient_refusal_reads_again(db: Engine) -> None:
    slug = _slug()
    sid, rid = _source(db)
    built = _build(slug)
    for _ in range(2):
        reader = cr.InMemoryReleaseReader(repository_id=rid, full_name=_REPO)
        reader.add_release(built.tag, built.assets, commit=built.commit, tree=built.tree,
                           on_default_branch=False)
        assert _sync(db, sid, reader).releases[0].reason == "commit_not_default"
        assert reader.calls["on_default_branch"] == 1
    fixed = _reader(rid, built)
    assert _sync(db, sid, fixed).releases[0].outcome == "staged"


def test_the_version_keeps_the_signature_and_the_trust_of_its_source(db: Engine) -> None:
    slug = _slug()
    sid, rid = _source(db)
    built = _build(slug)
    _sync(db, sid, _reader(rid, built))
    (row,) = _versions(db, slug)
    assert bytes(row.signature) == built.assets[ar.SIGNATURE_FILE]
    assert (row.publisher, row.tier) == ("aroh", "aroh")


def test_a_failed_refusal_audit_keeps_the_other_releases(db: Engine, monkeypatch: Any) -> None:
    bad, good = _slug(), _slug()
    sid, rid = _source(db)
    real = cr._audit

    def audit(conn: Any, action: str, detail: Mapping[str, Any]) -> None:
        if action == cr.ACTION_REFUSED:
            raise RuntimeError("the audit write failed")
        real(conn, action, detail)

    monkeypatch.setattr(cr, "_audit", audit)
    result = _sync(db, sid, _reader(rid, _bad_sig(_build(bad)), _build(good, "1.1.0")))
    outcomes = {o.tag: (o.outcome, o.reason) for o in result.releases}
    assert outcomes[f"{good}@1.1.0"] == ("staged", None)
    assert outcomes[f"{bad}@1.0.0"] == ("refused", "signature_invalid")
    assert len(_versions(db, good)) == 1


def test_this_suite_is_in_the_r8_must_run_list() -> None:
    assert "tests/unit/test_app_release_ingest_r8.py" in r8_lists.must_run()
