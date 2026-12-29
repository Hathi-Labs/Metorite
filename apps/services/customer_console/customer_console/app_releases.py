"""The ingest of the app release catalog (WS-STU PUB-2a-4, task 5601).

Spec: ``project-docs/specs/app_store.md`` §6.1 (sources), §6.2 (ingest),
§6.2a (the audit) and §6.3 (states). Tables: ``infra/customer_console/
041_app_release_catalog.sql``. This module adds no route and no screen.

One call, :func:`sync_source`, reads the releases of one source and stages
each release that passes. The flow for one source:

1. One connection takes a SESSION advisory lock for the source (§6.1 item
   6), and waits at most ``lock_wait_ms``. So two runs never ingest one
   source at the same time. A ``finally`` gives the lock back. When the
   give-back fails, the connection is invalidated, so the pool never gets
   back a connection that holds the lock.
2. The reader calls run outside each database transaction. Each database
   step is a short transaction with ``lock_timeout``, ``statement_timeout``
   and ``idle_in_transaction_session_timeout``. So a slow GitHub holds no
   table lock and no row.
3. The source row gives a :class:`~acb_common.app_release.ReleaseSource`.
   Its repository name is the CURRENT name of ``repository_id``, which the
   reader gives. Trust follows the id, never the name (§6.1 item 2).
4. The ingest sorts the releases by version, lowest first, with each bad tag
   last. It reads at most ``max_releases``, the newest by version. So a
   reader that lists the newest first loses no lower version.
5. Each release commits by itself. A refusal or an error writes no part of
   a version, and a crash keeps each release before it. A refusal writes one
   audit row in its own transaction. A failed audit write stops no other
   release.

The checks are those of ``acb_common.app_release``, the ONE module that
checks a release. This module writes no second copy of a check. It reads
the bytes, calls the checks in order, and writes the rows. The order:

* the tag, the asset names, the slug owner and the one-app rule, before any
  read;
* ``release.json`` (at most its cap), then the slug owner again, because
  another source can stage the slug while the read runs. A refusal row of this source, tag and
  ``release.json`` SHA-256 with a reason of :data:`FINAL_REASONS` ends the
  release here, with no other read and no new row;
* the version rule for a version that the slug holds already: the same
  SHA-256 writes nothing (G2), and another SHA-256 is ``version_changed``;
* the assets against the proof, the source, then the Ed25519 signature over
  the exact bytes that the parse read (:func:`ed25519_verify`);
* the commit of the tag and the default branch (§6.2 step 3);
* the zip (at most its cap) and the tree at the commit, then the whole
  ladder of :func:`acb_common.app_release.check_release`;
* in one transaction: the slug owner row (the primary key decides a race),
  the one-app rule again, the version row and the ``app_release.staged``
  audit row.

The audit (§6.2a) goes to ``control_audit`` with the actor
``system:app-release-sync`` and no organization. A refusal row is unique for
each source, tag, release SHA-256 and reason, so a sync that reads the same
bad release again writes no second row. The release SHA-256 of a refusal is
the SHA-256 of the bytes of ``release.json``, or null before the ingest
reads it. The row holds no text of an outside author: the tag goes in as its
SHA-256, and the slug and version only when the tag has a legal shape.
One sync writes at most ``max_refusals`` new refusal rows. It writes one
``app_release.refusals_capped`` row for the rest, once for each set.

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
from collections.abc import Callable, Iterator, Mapping, Sequence
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any, Protocol

from acb_common import app_release as ar
from acb_common.app_release import PriorVersion, ReleaseRefused, ReleaseSource
from acb_common.studio_templates.bundles import parse_version
from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine
from sqlalchemy.exc import OperationalError

from customer_console.audit import Actor, write_audit

__all__ = [
    "ACTION_CAPPED",
    "ACTION_REFUSED",
    "ACTION_STAGED",
    "ACTOR",
    "FINAL_REASONS",
    "MAX_REFUSALS_PER_SYNC",
    "MAX_RELEASES_PER_SYNC",
    "READER_TIMEOUT_SECONDS",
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
#: The audit actions of §6.2a item 3, and the one summary row of the cap.
ACTION_STAGED = "app_release.staged"
ACTION_REFUSED = "app_release.ingest_refused"
ACTION_CAPPED = "app_release.refusals_capped"
#: The one state that the ingest writes (§6.3). PUB-2b adds the moves.
STATE_STAGED = "staged"

#: The most releases that one sync reads: the newest by version.
MAX_RELEASES_PER_SYNC = 50
#: The most new refusal rows that one sync writes for one source.
MAX_REFUSALS_PER_SYNC = 20
#: The longest that one call of the reader may take (slice E sets it).
READER_TIMEOUT_SECONDS = 30
#: How long a sync waits for the lock of its source, by default.
LOCK_WAIT_MS = 30_000
#: The timeouts of each short database transaction, in milliseconds.
_TX_LOCK_TIMEOUT_MS = "5000"
_TX_STATEMENT_TIMEOUT_MS = "30000"
_TX_IDLE_TIMEOUT_MS = "30000"
#: The SQLSTATE of lock_timeout (lock_not_available).
_LOCK_NOT_AVAILABLE = "55P03"

#: The reasons that follow from the bytes of ``release.json`` alone. The
#: zip of a release that passes ``sha256_mismatch`` is fixed by the SHA-256
#: in ``release.json``, so a reason of its content follows from those bytes
#: too. A refusal row with one of these reasons for the same source, tag and
#: ``release.json`` SHA-256 ends the next ingest before the zip read.
#:
#: Each other reason can change with no change of ``release.json``, so it
#: is read again at each sync: the tag and the assets (a new upload), the
#: signature and the source (a new key or an edit of the row), the size and
#: SHA-256 of the zip (a new upload), the commit, the tag and the default
#: branch (git), the kit (the date), the version rules (the stored
#: versions) and the slug owner.
FINAL_REASONS: frozenset[str] = frozenset({
    "release_too_large", "json_not_utf8", "json_syntax", "json_duplicate_key",
    "json_too_deep", "json_bad_number", "json_not_object", "json_bad_text",
    "field_missing", "field_unknown", "field_type", "field_value", "format_unsupported",
    "tag_mismatch", "zip_name_mismatch",
    "zip_invalid", "zip_too_many_entries", "zip_unpacked_too_large", "zip_path_unsafe",
    "zip_link", "zip_special_file", "zip_nested_archive", "zip_duplicate_name",
    "zip_encrypted", "zip_method", "zip_header_mismatch", "zip_not_text", "zip_layout",
    "zip_zip64", "zip_flag_unknown", "zip_name_ambiguous",
    "path_not_allowed", "path_refused", "key_shape", "files_too_large",
    "manifest_too_large", "listing_missing", "listing_mismatch", "listing_key_unknown",
    "folder_invalid", "app_id_mismatch", "assets_unsupported",
})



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
    ingest counts it as an error, not as a refusal.

    ⚠️ **Each call has a deadline.** The implementation sets a timeout on
    each network call (at most :data:`READER_TIMEOUT_SECONDS`), and a call
    that passes it raises. The ingest holds the lock of the source while it
    reads, so a read with no deadline holds the source for ever. No call
    runs inside a database transaction."""

    def repository(self, repository_id: int) -> Repository:
        """The repository with the id *repository_id*, with its current name."""
        ...

    def list_releases(self, repository_id: int) -> Sequence[ReleaseRef]:
        """The published releases of the repository, in any order (GitHub
        lists the newest first). No draft. The ingest sorts them."""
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
        # The newest first, as GitHub lists them.
        return [r.ref for r in reversed(self.releases)]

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
    the exception, or ``slug_waits`` when an error on a lower version of the
    slug came first in the same sync). For a refusal, ``audit`` is ``written``, ``seen`` (a row
    was there), ``capped`` (the cap of the sync stopped it) or ``failed``."""

    release_id: int
    tag: str
    outcome: str
    reason: str | None = None
    version_id: int | None = None
    audit: str | None = None


@dataclass(frozen=True)
class SyncResult:
    """What :func:`sync_source` did with one source.

    ``outcome`` is ``synced``, ``missing`` (no such source row), ``stopped``
    (the source is not active), ``busy`` (another run held the source for
    longer than the wait), ``refused`` (the source row breaks §6.1, and
    ``reason`` is the code) or ``error`` (the reader failed before it listed
    a release). ``skipped`` counts the releases past the cap of the sync."""

    source_id: int
    outcome: str
    reason: str | None = None
    releases: tuple[ReleaseOutcome, ...] = ()
    skipped: int = 0


# --- the SQL ----------------------------------------------------------------


def lock_key(source_id: int) -> str:
    """The text of the advisory lock of one source (§6.1 item 6)."""
    return f"app_release_source:{source_id}"


@contextmanager
def _tx(engine: Engine) -> Iterator[Connection]:
    """One short transaction with its timeouts. No reader call runs in it."""
    with engine.begin() as conn:
        conn.execute(
            text("SELECT set_config('lock_timeout', :lock, true), "
                 "set_config('statement_timeout', :stmt, true), "
                 "set_config('idle_in_transaction_session_timeout', :idle, true)"),
            {"lock": _TX_LOCK_TIMEOUT_MS, "stmt": _TX_STATEMENT_TIMEOUT_MS,
             "idle": _TX_IDLE_TIMEOUT_MS},
        )
        yield conn


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _tag_sha256(tag: object) -> str:
    raw = tag if isinstance(tag, str) else repr(tag)
    return _sha256(raw.encode("utf-8", "surrogatepass"))


def _audit(conn: Connection, action: str, detail: Mapping[str, Any]) -> None:
    """Every record of this module, through the one writer. The target is the
    version when the tag gave a legal one, else the source."""
    slug, version = detail.get("slug"), detail.get("version")
    write_audit(
        conn, None, action, detail, actor=Actor(ACTOR, "system"),
        target_kind="app_release",
        target_id=f"{slug}@{version}" if slug and version else str(detail["source_id"]),
    )


@dataclass
class _Budget:
    """The refusal rows of one sync: how many it wrote, and the keys that
    the cap held back."""

    cap: int
    written: int = 0
    held: list[str] = field(default_factory=list)


def _record_refusal(engine: Engine, budget: _Budget, *, source_id: int, repository_id: int,
                    release_id: int | None, tag_sha256: str | None,
                    release_sha256: str | None, slug_version: tuple[str, str] | None,
                    exc: ReleaseRefused) -> str:
    """Write one refusal row in its own transaction, unless a row holds this
    source, tag, release SHA-256 and reason already (§6.2a item 4), or the
    cap of the sync is full. The lock of the source makes the read and the
    write one step. A failed write is logged and stops no other release.
    Answers ``written``, ``seen``, ``capped`` or ``failed``."""
    try:
        with _tx(engine) as conn:
            # The literal action lets the planner use the partial index.
            seen = conn.execute(
                text(
                    """
                    SELECT 1 FROM control_audit
                     WHERE action = 'app_release.ingest_refused'
                       AND detail->>'source_id' = :source_id
                       AND detail->>'release_sha256' IS NOT DISTINCT FROM CAST(:rel AS text)
                       AND organization_id IS NULL
                       AND actor = :actor
                       AND detail->>'tag_sha256' IS NOT DISTINCT FROM CAST(:tag AS text)
                       AND detail->>'reason' = :reason
                     LIMIT 1
                    """
                ),
                {"actor": ACTOR, "source_id": str(source_id), "tag": tag_sha256,
                 "rel": release_sha256, "reason": exc.code},
            ).first()
            if seen is not None:
                return "seen"
            if budget.written >= budget.cap:
                budget.held.append(f"{tag_sha256}:{release_sha256}:{exc.code}")
                return "capped"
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
        budget.written += 1
        return "written"
    except Exception as exc2:  # a failed audit write stops no other release
        log.warning("app release refusal audit failed: source %s, release %s, %s",
                    source_id, release_id, type(exc2).__name__)
        return "failed"


def _record_capped(engine: Engine, budget: _Budget, source_id: int) -> None:
    """One summary row for the refusals that the cap held back. A sync that
    holds back the same set again writes no second row."""
    if not budget.held:
        return
    digest = _sha256("\n".join(sorted(budget.held)).encode("utf-8"))
    try:
        with _tx(engine) as conn:
            seen = conn.execute(
                text(
                    """
                    SELECT 1 FROM control_audit
                     WHERE action = 'app_release.refusals_capped'
                       AND detail->>'source_id' = :source_id
                       AND detail->>'release_sha256' IS NULL
                       AND detail->>'digest' = :digest
                     LIMIT 1
                    """
                ),
                {"source_id": str(source_id), "digest": digest},
            ).first()
            if seen is None:
                _audit(conn, ACTION_CAPPED, {"source_id": source_id, "release_sha256": None,
                                             "suppressed": len(budget.held), "cap": budget.cap,
                                             "digest": digest})
    except Exception as exc:  # the summary row stops nothing
        log.warning("app release cap audit failed: source %s, %s", source_id,
                    type(exc).__name__)


def _final_refusal(conn: Connection, *, source_id: int, tag_sha256: str,
                   release_sha256: str) -> str | None:
    """The reason of a refusal row of this source, tag and ``release.json``
    SHA-256 that is in :data:`FINAL_REASONS`, or None."""
    return conn.execute(
        text(
            """
            SELECT detail->>'reason' FROM control_audit
             WHERE action = 'app_release.ingest_refused'
               AND detail->>'source_id' = :source_id
               AND detail->>'release_sha256' = :rel
               AND organization_id IS NULL
               AND actor = :actor
               AND detail->>'tag_sha256' = :tag
               AND detail->>'reason' = ANY(:reasons)
             LIMIT 1
            """
        ),
        {"source_id": str(source_id), "rel": release_sha256, "actor": ACTOR,
         "tag": tag_sha256, "reasons": sorted(FINAL_REASONS)},
    ).scalar()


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


def _owned_slugs(conn: Connection, source_id: int) -> list[str]:
    return list(conn.execute(
        text("SELECT slug FROM app_release_slug WHERE source_id = :source_id"),
        {"source_id": source_id},
    ).scalars())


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


# --- the order --------------------------------------------------------------


def _order(refs: Sequence[ReleaseRef], limit: int) -> tuple[list[ReleaseRef], int]:
    """The releases to read, lowest version first, with each bad tag last.
    At most *limit*, the newest by version. Answers them and the count of
    the others."""
    good: list[tuple[Any, int, ReleaseRef]] = []
    bad: list[ReleaseRef] = []
    for i, ref in enumerate(refs):
        try:
            _slug, version = ar.parse_tag(ref.tag)
        except ReleaseRefused:
            bad.append(ref)
            continue
        good.append((parse_version(version), i, ref))
    good.sort(key=lambda item: (item[0], item[1]))
    ordered = [ref for *_, ref in good]
    if len(ordered) >= limit:
        chosen = ordered[len(ordered) - limit:]
    else:
        chosen = ordered + bad[:limit - len(ordered)]
    return chosen, len(refs) - len(chosen)


# --- the ingest -------------------------------------------------------------


@dataclass
class _Seen:
    """What the ingest of one release knows when a refusal comes."""

    tag_sha256: str
    release_sha256: str | None = None
    slug_version: tuple[str, str] | None = None


def _stage(engine: Engine, *, source_id: int, source: ReleaseSource, ref: ReleaseRef,
           reader: ReleaseReader, today: date,
           verify: Callable[[bytes, bytes, bytes], bool], seen: _Seen) -> ReleaseOutcome:
    """Check one release and write its version. Each refusal raises
    :class:`ReleaseRefused`. The reader runs outside each transaction."""
    repo = source.repository_id
    slug, version = ar.parse_tag(ref.tag)
    seen.slug_version = (slug, version)
    ar.check_assets(slug, version, ref.assets)
    with _tx(engine) as conn:
        owner = _slug_owner(conn, slug)
        owned = _owned_slugs(conn, source_id)
    ar.check_slug_owner(owner, source_id)
    ar.check_one_app(source, slug, owned)

    data = reader.read_asset(repo, ref, ar.RELEASE_FILE, ar.MAX_RELEASE_BYTES)
    seen.release_sha256 = _sha256(data)
    with _tx(engine) as conn:
        final = _final_refusal(conn, source_id=source_id, tag_sha256=seen.tag_sha256,
                               release_sha256=seen.release_sha256)
        prior = _prior(conn, slug)
        owner = _slug_owner(conn, slug)
    # Another source can stage the slug while the first read runs. So the
    # owner check comes again before the version rule reads its versions.
    ar.check_slug_owner(owner, source_id)
    if final is not None:
        # These bytes got a refusal that only these bytes decide. No new
        # read and no new row.
        return ReleaseOutcome(ref.release_id, ref.tag, "refused", reason=final, audit="seen")
    release = ar.parse_release_json(data)
    # When the slug holds this version, the same SHA-256 writes nothing (G2),
    # and another SHA-256 raises version_changed. No other read happens.
    held = (release.slug, release.version) == (slug, version) and any(
        p.version == version for p in prior)
    if held and not ar.check_version(version, release.sha256, (), prior):
        return ReleaseOutcome(ref.release_id, ref.tag, "unchanged")

    ar.check_assets(slug, version, ref.assets, proof_type=release.proof_type)
    ar.check_source(release, None, source)
    signature: bytes | None = None
    if ar.SIGNATURE_FILE in ref.assets:
        signature = reader.read_asset(repo, ref, ar.SIGNATURE_FILE, ar.MAX_SIGNATURE_BYTES)
    # The exact bytes that parse_release_json read. No other copy.
    ar.check_signature(data, signature or b"", source, verify)

    ar.check_commit_place(release, reader.tag_commit(repo, ref.tag),
                          reader.on_default_branch(repo, release.commit))

    name = ar.zip_name(slug, version)
    assets = {ar.RELEASE_FILE: data,
              name: reader.read_asset(repo, ref, name, ar.MAX_ZIP_BYTES)}
    if signature is not None:
        assets[ar.SIGNATURE_FILE] = signature
    tree = reader.tree(repo, release.commit)
    checked = ar.check_release(tag=ref.tag, assets=assets, source=source, tree=tree,
                               prior=prior, today=today)
    if not checked.new:
        return ReleaseOutcome(ref.release_id, ref.tag, "unchanged")

    r = checked.release
    with _tx(engine) as conn:
        # The first source that stages a slug owns it. The primary key
        # decides a race of two sources: the second waits for the first, and
        # then reads the owner that the first wrote.
        conn.execute(
            text("INSERT INTO app_release_slug (slug, source_id) VALUES (:slug, :source_id) "
                 "ON CONFLICT (slug) DO NOTHING"),
            {"slug": slug, "source_id": source_id},
        )
        ar.check_slug_owner(_slug_owner(conn, slug), source_id)
        ar.check_one_app(source, slug, _owned_slugs(conn, source_id))
        version_id = conn.execute(
            text(
                """
                INSERT INTO app_release_version
                    (slug, version, source_id, tag, commit_sha, zip, sha256, size,
                     release_json, signature, publisher, tier, proof_type, key_id,
                     kit_version, components, deprecated, state)
                VALUES
                    (:slug, :version, :source_id, :tag, :commit, :zip, :sha256, :size,
                     :release_json, :signature, :publisher, :tier, :proof_type, :key_id,
                     :kit_version, CAST(:components AS jsonb), CAST(:deprecated AS jsonb),
                     :state)
                RETURNING id
                """
            ),
            {"slug": slug, "version": version, "source_id": source_id, "tag": ref.tag,
             "commit": r.commit, "zip": assets[name], "sha256": r.sha256, "size": r.size,
             "release_json": data, "signature": signature, "publisher": source.publisher,
             "tier": source.tier, "proof_type": r.proof_type, "key_id": r.key_id,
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
            "publisher": source.publisher,
            "tier": source.tier,
            "proof_type": r.proof_type,
            "kit_version": checked.folder.kit_version,
            "state": STATE_STAGED,
        })
    return ReleaseOutcome(ref.release_id, ref.tag, "staged", version_id=version_id)


def _ingest(engine: Engine, budget: _Budget, *, source_id: int, source: ReleaseSource,
            ref: ReleaseRef, reader: ReleaseReader, today: date,
            verify: Callable[[bytes, bytes, bytes], bool]) -> ReleaseOutcome:
    seen = _Seen(tag_sha256=_tag_sha256(ref.tag))
    try:
        return _stage(engine, source_id=source_id, source=source, ref=ref, reader=reader,
                      today=today, verify=verify, seen=seen)
    except ReleaseRefused as exc:
        # The write transaction did not commit, so no part of the version stays.
        audit = _record_refusal(engine, budget, source_id=source_id,
                                repository_id=source.repository_id,
                                release_id=ref.release_id, tag_sha256=seen.tag_sha256,
                                release_sha256=seen.release_sha256,
                                slug_version=seen.slug_version, exc=exc)
        return ReleaseOutcome(ref.release_id, ref.tag, "refused", reason=exc.code, audit=audit)
    except Exception as exc:  # one bad release never stops the others
        # No text of the release goes to the log: the ids and the class only.
        log.warning("app release ingest error: source %s, release %s, %s",
                    source_id, ref.release_id, type(exc).__name__)
        return ReleaseOutcome(ref.release_id, ref.tag, "error", reason=type(exc).__name__)


def _sync_locked(engine: Engine, source_id: int, reader: ReleaseReader, *, today: date,
                 verify: Callable[[bytes, bytes, bytes], bool], max_releases: int,
                 max_refusals: int) -> SyncResult:
    budget = _Budget(cap=max_refusals)
    with _tx(engine) as conn:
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
        _record_refusal(engine, budget, source_id=source_id, repository_id=row.repository_id,
                        release_id=None, tag_sha256=None, release_sha256=None,
                        slug_version=None, exc=exc)
        return SyncResult(source_id, "refused", reason=exc.code)
    except Exception as exc:  # the reader failed, and the next sync tries again
        log.warning("app release sync error: source %s, %s", source_id, type(exc).__name__)
        return SyncResult(source_id, "error", reason=type(exc).__name__)
    chosen, skipped = _order(refs, max_releases)
    # A slug whose release ended in an error stages no higher version in this
    # sync. Else the next sync refuses the lower one as `version_not_higher`,
    # and the error loses it for good (§6.2, "loses no lower version").
    waiting: set[str] = set()
    outcomes_list: list[ReleaseOutcome] = []
    for ref in chosen:
        try:
            slug: str | None = ar.parse_tag(ref.tag)[0]
        except ReleaseRefused:
            slug = None
        if slug is not None and slug in waiting:
            outcomes_list.append(
                ReleaseOutcome(ref.release_id, ref.tag, "error", reason="slug_waits"))
            continue
        outcome = _ingest(engine, budget, source_id=source_id, source=source, ref=ref,
                          reader=reader, today=today, verify=verify)
        if outcome.outcome == "error" and slug is not None:
            waiting.add(slug)
        outcomes_list.append(outcome)
    outcomes = tuple(outcomes_list)
    _record_capped(engine, budget, source_id)
    return SyncResult(source_id, "synced", releases=outcomes, skipped=skipped)


def sync_source(engine: Engine, source_id: int, reader: ReleaseReader, *,
                today: date | None = None,
                verify: Callable[[bytes, bytes, bytes], bool] = ed25519_verify,
                lock_wait_ms: int = LOCK_WAIT_MS,
                max_releases: int = MAX_RELEASES_PER_SYNC,
                max_refusals: int = MAX_REFUSALS_PER_SYNC) -> SyncResult:
    """Read the releases of the source *source_id* and stage each one that
    passes (§6.2). A session advisory lock holds the source (§6.1 item 6).

    *today* is the date of the kit check, by default the date in UTC.
    *verify* is the Ed25519 check, :func:`ed25519_verify` by default. A run
    that waits more than *lock_wait_ms* for the source answers ``busy``.
    *lock_wait_ms* must be 1 or more, because a ``lock_timeout`` of 0 waits
    for ever."""
    if isinstance(lock_wait_ms, bool) or int(lock_wait_ms) < 1:
        raise ValueError("lock_wait_ms must be 1 or more")
    day = today or datetime.now(UTC).date()
    key = {"key": lock_key(source_id)}
    lock_conn = engine.connect()
    # "none": no lock. "held": the lock is ours. "unknown": an error came
    # after the lock call, so the session may hold it.
    state = "none"
    try:
        try:
            state = "unknown"
            with lock_conn.begin():
                lock_conn.execute(text("SELECT set_config('lock_timeout', :ms, true)"),
                                  {"ms": str(int(lock_wait_ms))})
                lock_conn.execute(text("SELECT pg_advisory_lock(hashtext(:key))"), key)
            state = "held"
        except OperationalError as exc:
            if getattr(exc.orig, "sqlstate", None) == _LOCK_NOT_AVAILABLE:
                # The wait ended, and the transaction rolled back the request.
                state = "none"
                return SyncResult(source_id, "busy")
            raise
        return _sync_locked(engine, source_id, reader, today=day, verify=verify,
                            max_releases=max_releases, max_refusals=max_refusals)
    finally:
        _give_back(lock_conn, key, state)


def _give_back(conn: Connection, key: Mapping[str, str], state: str) -> None:
    """Give back the lock of the source. When that fails, or when it is not
    clear that the session is free, invalidate the connection: the pool
    then closes it, and the server ends each lock of its session."""
    free = state == "none"
    if state != "none":
        try:
            with conn.begin():
                unlocked = conn.execute(
                    text("SELECT pg_advisory_unlock(hashtext(:key))"), key).scalar()
            free = state == "held" and unlocked is True
        except Exception:  # the session state is not clear
            free = False
    if not free:
        conn.invalidate()
    conn.close()
