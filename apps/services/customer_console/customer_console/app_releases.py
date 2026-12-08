"""The ingest of the app release catalog (WS-STU PUB-2a-4, task 5601).

Spec: ``project-docs/specs/app_store.md`` §6.1 (sources), §6.2 (ingest),
§6.2a (the audit) and §6.3 (states). Tables: ``infra/customer_console/
041_app_release_catalog.sql``. This module adds no route and no screen.

One call, :func:`sync_source`, reads each release of one source and stages
each release that passes. The flow for one source:

1. One transaction holds ``pg_advisory_xact_lock`` for the source (§6.1
   item 6). So two runs never ingest one source at the same time.
2. The source row gives a :class:`~acb_common.app_release.ReleaseSource`.
   Its repository name is the CURRENT name of ``repository_id``, which the
   reader gives. Trust follows the id, never the name (§6.1 item 2).
3. Each release runs in its own savepoint. A refusal or an error rolls the
   savepoint back, so no part of a version stays. A refusal then writes one
   audit row. One bad release never stops the others.

The checks are those of ``acb_common.app_release``, the ONE module that
checks a release. This module writes no second copy of a check. It reads
the bytes, calls the checks in order, and writes the rows. The order:

* the tag, the asset names and the slug owner, before any read;
* ``release.json`` (at most its cap), then the version rule for a version
  that the slug holds already: the same SHA-256 writes nothing (G2), and
  another SHA-256 is ``version_changed``;
* the assets against the proof, the source, then the Ed25519 signature over
  the exact bytes that the parse read (:func:`ed25519_verify`);
* the commit of the tag and the default branch (§6.2 step 3);
* the zip (at most its cap) and the tree at the commit, then the whole
  ladder of :func:`acb_common.app_release.check_release`;
* the slug owner row (the primary key decides a race), the version row and
  the ``app_release.staged`` audit row, in the one savepoint.

The audit (§6.2a) goes to ``control_audit`` with the actor
``system:app-release-sync`` and no organization. A refusal row is unique for
each source, tag, release SHA-256 and reason, so a sync that reads the same
bad release again writes no second row. The release SHA-256 of a refusal is
the SHA-256 of the bytes of ``release.json``, or null before the ingest
reads it. The row holds no text of an outside author: the tag goes in as its
SHA-256, and the slug and version only when the tag has a legal shape.

An exception that is not a refusal (a reader that fails, a bug in a check)
writes no version and no audit row. The outcome says ``error``, and the next
sync reads the release again.

The reader of GitHub is a later slice. :class:`ReleaseReader` is its
contract, and :class:`InMemoryReleaseReader` is the fake that the tests use.

Fences: ``tests/unit/test_app_release_ingest.py`` and
``tests/unit/test_app_release_ingest_r8.py`` (R8).
"""
from __future__ import annotations

import hashlib
import json
import logging
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Protocol

from acb_common import app_release as ar
from acb_common.app_release import PriorVersion, ReleaseRefused, ReleaseSource
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

__all__ = [
    "ACTION_REFUSED",
    "ACTION_STAGED",
    "ACTOR",
    "InMemoryReleaseReader",
    "ReleaseOutcome",
    "ReleaseReader",
    "ReleaseRef",
    "Repository",
    "SyncResult",
    "ed25519_verify",
    "lock_key",
    "sync_source",
]

log = logging.getLogger(__name__)

#: The actor of each audit row of the ingest (§6.2a item 2).
ACTOR = "system:app-release-sync"
#: The audit actions of §6.2a item 3.
ACTION_STAGED = "app_release.staged"
ACTION_REFUSED = "app_release.ingest_refused"
#: The one state that the ingest writes (§6.3). PUB-2b adds the moves.
STATE_STAGED = "staged"


# --- the reader contract ----------------------------------------------------


@dataclass(frozen=True)
class Repository:
    """A GitHub repository, read by its id. ``full_name`` is its current
    ``owner/name``."""

    repository_id: int
    full_name: str


@dataclass(frozen=True)
class ReleaseRef:
    """One published release of a repository: its GitHub id, its tag and
    the names of its assets. The reader lists no draft."""

    release_id: int
    tag: str
    assets: tuple[str, ...]


class ReleaseReader(Protocol):
    """What the ingest reads from GitHub. The GitHub reader is a later slice.

    Each method reads one thing. Each failure raises an exception, and the
    ingest counts it as an error, not as a refusal."""

    def repository(self, repository_id: int) -> Repository:
        """The repository with the id *repository_id*, with its current name."""
        ...

    def list_releases(self, repository_id: int) -> Sequence[ReleaseRef]:
        """The published releases of the repository. No draft."""
        ...

    def read_asset(self, repository_id: int, release: ReleaseRef, name: str,
                   limit: int) -> bytes:
        """The bytes of the asset *name* of *release*. The read stops after
        ``limit + 1`` bytes, so a large asset costs no more than its cap,
        and the check of its size refuses it."""
        ...

    def tag_commit(self, repository_id: int, tag: str) -> str:
        """The commit SHA-1 that the tag names. An annotated tag resolves to
        its commit."""
        ...

    def on_default_branch(self, repository_id: int, commit: str) -> bool:
        """True when the default branch of the repository holds *commit*."""
        ...

    def tree(self, repository_id: int, commit: str) -> Mapping[str, str]:
        """Each file path of the git tree at *commit*, with its blob SHA-1."""
        ...


@dataclass
class _FakeRelease:
    ref: ReleaseRef
    assets: dict[str, bytes]
    commit: str
    on_default_branch: bool


@dataclass
class InMemoryReleaseReader:
    """A :class:`ReleaseReader` in memory, for the tests.

    :meth:`add_release` adds a release with its assets, the commit of its tag,
    its tree and the answer of the default branch. :attr:`fail` maps a
    method name to an exception that the method raises. :attr:`calls` counts
    each call by method name. :attr:`before_read` runs before each asset read."""

    repository_id: int
    full_name: str
    releases: list[_FakeRelease] = field(default_factory=list)
    trees: dict[str, dict[str, str]] = field(default_factory=dict)
    fail: dict[str, BaseException] = field(default_factory=dict)
    calls: dict[str, int] = field(default_factory=dict)
    before_read: Callable[[], None] | None = None

    def add_release(self, tag: str, assets: Mapping[str, bytes], *, commit: str,
                    tree: Mapping[str, str] | None = None, on_default_branch: bool = True,
                    release_id: int | None = None) -> ReleaseRef:
        ref = ReleaseRef(release_id=release_id or len(self.releases) + 1, tag=tag,
                         assets=tuple(assets))
        self.releases.append(_FakeRelease(ref, dict(assets), commit, on_default_branch))
        if tree is not None:
            self.trees[commit] = dict(tree)
        return ref

    def _call(self, name: str) -> None:
        self.calls[name] = self.calls.get(name, 0) + 1
        if name in self.fail:
            raise self.fail[name]

    def _check_repository(self, repository_id: int) -> None:
        if repository_id != self.repository_id:
            raise LookupError("no such repository")

    def repository(self, repository_id: int) -> Repository:
        self._call("repository")
        self._check_repository(repository_id)
        return Repository(self.repository_id, self.full_name)

    def list_releases(self, repository_id: int) -> Sequence[ReleaseRef]:
        self._call("list_releases")
        self._check_repository(repository_id)
        return [r.ref for r in self.releases]

    def _release(self, tag: str) -> _FakeRelease:
        for r in self.releases:
            if r.ref.tag == tag:
                return r
        raise LookupError("no such tag")

    def read_asset(self, repository_id: int, release: ReleaseRef, name: str,
                   limit: int) -> bytes:
        self._call("read_asset")
        self._check_repository(repository_id)
        if self.before_read is not None:
            self.before_read()
        return self._release(release.tag).assets[name][:limit + 1]

    def tag_commit(self, repository_id: int, tag: str) -> str:
        self._call("tag_commit")
        self._check_repository(repository_id)
        return self._release(tag).commit

    def on_default_branch(self, repository_id: int, commit: str) -> bool:
        self._call("on_default_branch")
        self._check_repository(repository_id)
        return any(r.commit == commit and r.on_default_branch for r in self.releases)

    def tree(self, repository_id: int, commit: str) -> Mapping[str, str]:
        self._call("tree")
        self._check_repository(repository_id)
        return dict(self.trees[commit])


# --- the signature ----------------------------------------------------------


def ed25519_verify(public_key: bytes, signature: bytes, data: bytes) -> bool:
    """True when *signature* is a valid Ed25519 signature of *data* by the
    raw 32-byte *public_key* (§5.3, G3). ``cryptography`` checks it."""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        Ed25519PublicKey.from_public_bytes(public_key).verify(signature, data)
    except (InvalidSignature, ValueError):
        return False
    return True


# --- the outcomes -----------------------------------------------------------


@dataclass(frozen=True)
class ReleaseOutcome:
    """What the ingest did with one release.

    ``outcome`` is ``staged`` (a new version row), ``unchanged`` (the slug
    holds this version with this SHA-256), ``refused`` (``reason`` is a code
    of ``app_release.REASONS``) or ``error`` (``reason`` is the class name of
    the exception)."""

    release_id: int
    tag: str
    outcome: str
    reason: str | None = None
    version_id: int | None = None


@dataclass(frozen=True)
class SyncResult:
    """What :func:`sync_source` did with one source.

    ``outcome`` is ``synced``, ``missing`` (no such source row), ``stopped``
    (the source is not active), ``refused`` (the source row breaks §6.1, and
    ``reason`` is the code) or ``error`` (the reader failed before it listed
    a release)."""

    source_id: int
    outcome: str
    reason: str | None = None
    releases: tuple[ReleaseOutcome, ...] = ()


# --- the SQL ----------------------------------------------------------------


def lock_key(source_id: int) -> str:
    """The text of the advisory lock of one source (§6.1 item 6)."""
    return f"app_release_source:{source_id}"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _tag_sha256(tag: object) -> str:
    raw = tag if isinstance(tag, str) else repr(tag)
    return _sha256(raw.encode("utf-8", "surrogatepass"))


def _audit(conn: Connection, action: str, detail: Mapping[str, Any]) -> None:
    conn.execute(
        text(
            "INSERT INTO control_audit (organization_id, actor, action, detail) "
            "VALUES (NULL, :actor, :action, CAST(:detail AS jsonb))"
        ),
        {"actor": ACTOR, "action": action, "detail": json.dumps(dict(detail))},
    )


def _audit_refusal(conn: Connection, *, source_id: int, repository_id: int,
                   release_id: int | None, tag_sha256: str | None,
                   release_sha256: str | None, slug_version: tuple[str, str] | None,
                   exc: ReleaseRefused) -> None:
    """Write one refusal row, unless a row holds this source, tag, release
    SHA-256 and reason already (§6.2a item 4). The advisory lock of the
    source makes the read and the write one step."""
    seen = conn.execute(
        text(
            """
            SELECT 1 FROM control_audit
             WHERE action = :action
               AND organization_id IS NULL
               AND actor = :actor
               AND detail->>'source_id' = :source_id
               AND detail->>'tag_sha256' IS NOT DISTINCT FROM CAST(:tag AS text)
               AND detail->>'release_sha256' IS NOT DISTINCT FROM CAST(:rel AS text)
               AND detail->>'reason' = :reason
             LIMIT 1
            """
        ),
        {"action": ACTION_REFUSED, "actor": ACTOR, "source_id": str(source_id),
         "tag": tag_sha256, "rel": release_sha256, "reason": exc.code},
    ).first()
    if seen is not None:
        return
    detail: dict[str, Any] = {
        "source_id": source_id,
        "repository_id": repository_id,
        "release_id": release_id,
        "tag_sha256": tag_sha256,
        "release_sha256": release_sha256,
        "reason": exc.code,
        "message": exc.message,
        "where": exc.where,
    }
    if slug_version is not None:
        detail["slug"], detail["version"] = slug_version
    if exc.problems:
        detail["problem_count"] = len(exc.problems)
    _audit(conn, ACTION_REFUSED, detail)


def _source_row(conn: Connection, source_id: int) -> Any:
    return conn.execute(
        text(
            "SELECT id, repository_id, tier, publisher, proof_type, public_key, app_root, active "
            "FROM app_release_source WHERE id = :id"
        ),
        {"id": source_id},
    ).first()


def _slug_owner(conn: Connection, slug: str) -> int | None:
    return conn.execute(
        text("SELECT source_id FROM app_release_slug WHERE slug = :slug"), {"slug": slug}
    ).scalar()


def _prior(conn: Connection, slug: str) -> list[PriorVersion]:
    rows = conn.execute(
        text(
            "SELECT version, sha256, components, deprecated FROM app_release_version "
            "WHERE slug = :slug"
        ),
        {"slug": slug},
    ).all()
    return [PriorVersion(r.version, r.sha256, tuple(r.components), tuple(r.deprecated))
            for r in rows]


# --- the ingest -------------------------------------------------------------


@dataclass
class _Seen:
    """What the ingest of one release knows when a refusal comes."""

    tag_sha256: str
    release_sha256: str | None = None
    slug_version: tuple[str, str] | None = None


def _stage(conn: Connection, *, source_id: int, source: ReleaseSource, ref: ReleaseRef,
           reader: ReleaseReader, today: date,
           verify: Callable[[bytes, bytes, bytes], bool], seen: _Seen) -> ReleaseOutcome:
    """Check one release and write its version. Each refusal raises
    :class:`ReleaseRefused`. The caller holds the savepoint."""
    repo = source.repository_id
    slug, version = ar.parse_tag(ref.tag)
    seen.slug_version = (slug, version)
    ar.check_assets(slug, version, ref.assets)
    ar.check_slug_owner(_slug_owner(conn, slug), source_id)

    data = reader.read_asset(repo, ref, ar.RELEASE_FILE, ar.MAX_RELEASE_BYTES)
    seen.release_sha256 = _sha256(data)
    release = ar.parse_release_json(data)
    prior = _prior(conn, slug)
    # When the slug holds this version, the same SHA-256 writes nothing (G2),
    # and another SHA-256 raises version_changed. No other read happens.
    held = (release.slug, release.version) == (slug, version) and any(
        p.version == version for p in prior)
    if held and not ar.check_version(version, release.sha256, (), prior):
        return ReleaseOutcome(ref.release_id, ref.tag, "unchanged")

    ar.check_assets(slug, version, ref.assets, proof_type=release.proof_type)
    ar.check_source(release, None, source)
    signature = b""
    if ar.SIGNATURE_FILE in ref.assets:
        signature = reader.read_asset(repo, ref, ar.SIGNATURE_FILE, ar.MAX_SIGNATURE_BYTES)
    # The exact bytes that parse_release_json read. No other copy.
    ar.check_signature(data, signature, source, verify)

    ar.check_commit_place(release, reader.tag_commit(repo, ref.tag),
                          reader.on_default_branch(repo, release.commit))

    name = ar.zip_name(slug, version)
    assets = {ar.RELEASE_FILE: data,
              name: reader.read_asset(repo, ref, name, ar.MAX_ZIP_BYTES)}
    if ar.SIGNATURE_FILE in ref.assets:
        assets[ar.SIGNATURE_FILE] = signature
    tree = reader.tree(repo, release.commit)
    checked = ar.check_release(tag=ref.tag, assets=assets, source=source, tree=tree,
                               prior=prior, today=today)
    if not checked.new:
        return ReleaseOutcome(ref.release_id, ref.tag, "unchanged")

    # The first source that stages a slug owns it. The primary key decides a
    # race of two sources: the second waits for the first, and then reads
    # the owner that the first wrote.
    conn.execute(
        text("INSERT INTO app_release_slug (slug, source_id) VALUES (:slug, :source_id) "
             "ON CONFLICT (slug) DO NOTHING"),
        {"slug": slug, "source_id": source_id},
    )
    ar.check_slug_owner(_slug_owner(conn, slug), source_id)

    r = checked.release
    version_id = conn.execute(
        text(
            """
            INSERT INTO app_release_version
                (slug, version, source_id, tag, commit_sha, zip, sha256, size,
                 release_json, proof_type, key_id, kit_version, components,
                 deprecated, state)
            VALUES
                (:slug, :version, :source_id, :tag, :commit, :zip, :sha256, :size,
                 :release_json, :proof_type, :key_id, :kit_version,
                 CAST(:components AS jsonb), CAST(:deprecated AS jsonb), :state)
            RETURNING id
            """
        ),
        {"slug": slug, "version": version, "source_id": source_id, "tag": ref.tag,
         "commit": r.commit, "zip": assets[name], "sha256": r.sha256, "size": r.size,
         "release_json": data, "proof_type": r.proof_type, "key_id": r.key_id,
         "kit_version": checked.folder.kit_version,
         "components": json.dumps(list(checked.folder.components)),
         "deprecated": json.dumps(list(checked.folder.listing.deprecated)),
         "state": STATE_STAGED},
    ).scalar_one()
    _audit(conn, ACTION_STAGED, {
        "source_id": source_id,
        "repository_id": repo,
        "release_id": ref.release_id,
        "version_id": version_id,
        "slug": slug,
        "version": version,
        "tag_sha256": seen.tag_sha256,
        "release_sha256": seen.release_sha256,
        "sha256": r.sha256,
        "commit": r.commit,
        "proof_type": r.proof_type,
        "kit_version": checked.folder.kit_version,
        "state": STATE_STAGED,
    })
    return ReleaseOutcome(ref.release_id, ref.tag, "staged", version_id=version_id)


def _ingest(conn: Connection, *, source_id: int, source: ReleaseSource, ref: ReleaseRef,
            reader: ReleaseReader, today: date,
            verify: Callable[[bytes, bytes, bytes], bool]) -> ReleaseOutcome:
    seen = _Seen(tag_sha256=_tag_sha256(ref.tag))
    try:
        with conn.begin_nested():
            return _stage(conn, source_id=source_id, source=source, ref=ref, reader=reader,
                          today=today, verify=verify, seen=seen)
    except ReleaseRefused as exc:
        # The savepoint is rolled back, so no part of the version stays.
        _audit_refusal(conn, source_id=source_id, repository_id=source.repository_id,
                       release_id=ref.release_id, tag_sha256=seen.tag_sha256,
                       release_sha256=seen.release_sha256, slug_version=seen.slug_version,
                       exc=exc)
        return ReleaseOutcome(ref.release_id, ref.tag, "refused", reason=exc.code)
    except Exception as exc:  # one bad release never stops the others
        # No text of the release goes to the log: the ids and the class only.
        log.warning("app release ingest error: source %s, release %s, %s",
                    source_id, ref.release_id, type(exc).__name__)
        return ReleaseOutcome(ref.release_id, ref.tag, "error", reason=type(exc).__name__)


def sync_source(engine: Engine, source_id: int, reader: ReleaseReader, *,
                today: date | None = None,
                verify: Callable[[bytes, bytes, bytes], bool] = ed25519_verify) -> SyncResult:
    """Read each release of the source *source_id* and stage each one that
    passes (§6.2). One transaction holds the advisory lock of the source.

    *today* is the date of the kit check, by default the date in UTC.
    *verify* is the Ed25519 check, :func:`ed25519_verify` by default."""
    day = today or datetime.now(UTC).date()
    with engine.begin() as conn:
        conn.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),
                     {"key": lock_key(source_id)})
        row = _source_row(conn, source_id)
        if row is None:
            return SyncResult(source_id, "missing")
        if not row.active:
            return SyncResult(source_id, "stopped")
        try:
            repo = reader.repository(row.repository_id)
            if repo.repository_id != row.repository_id:
                raise LookupError("the reader answered another repository")
            source = ReleaseSource(
                repository_id=row.repository_id, repository=repo.full_name, tier=row.tier,
                publisher=row.publisher, proof_type=row.proof_type,
                public_key=row.public_key, app_root=row.app_root)
            ar.check_source_record(source)
            refs = list(reader.list_releases(row.repository_id))
        except ReleaseRefused as exc:
            _audit_refusal(conn, source_id=source_id, repository_id=row.repository_id,
                           release_id=None, tag_sha256=None, release_sha256=None,
                           slug_version=None, exc=exc)
            return SyncResult(source_id, "refused", reason=exc.code)
        except Exception as exc:  # the reader failed, and the next sync tries again
            log.warning("app release sync error: source %s, %s", source_id,
                        type(exc).__name__)
            return SyncResult(source_id, "error", reason=type(exc).__name__)
        outcomes = tuple(
            _ingest(conn, source_id=source_id, source=source, ref=ref, reader=reader,
                    today=day, verify=verify)
            for ref in refs)
        return SyncResult(source_id, "synced", releases=outcomes)
