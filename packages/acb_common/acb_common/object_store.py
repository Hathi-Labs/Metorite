"""The object store — the one seam to file bytes (MT-1g-1, D108).

Spec: ``project-docs/specs/saas_multitenancy.md`` MT-1g. Decision: D108
(owner, 2026-10-20). Fence: ``tests/unit/test_object_store.py``.

Postgres keeps rows a query reads. This store keeps file bytes that no SQL
predicate reads: uploads, generated files, media and bundles. The box's disk
is a cache, never the only copy.

**Keys.** Every object lives at ``<organization_id>/<app>/<object id>``. The
seam makes the key from the tenant bound to the caller's context
(``acb_common.db.current_tenant``). A job with no bound tenant may pass
``organization_id`` explicitly. When a tenant is bound, an explicit
``organization_id`` must equal it, or the call is refused, because a key
holds its organization and a careless caller would copy it from there. The
seam never takes a tenant from request input (R5). A caller stores the
returned key in its own row.

**Isolation.** One app credential can read every tenant's objects, so the
store cannot do what FORCE RLS does for a table. This seam does it: every
read, head and delete parses the key and refuses one whose organization is
not the caller's (:class:`ObjectKeyRefused`). The check is the isolation.

**Backend.** ``OBJECT_STORE_BACKEND`` is ``s3`` by default. ``gcs`` is Google
Cloud Storage with the identity of the VM (AROH-6, the Aroh deployment). Any
other value turns the store off.

* **gcs.** No key is stored. The seam reads a token of the attached service
  account from the metadata server, and sends it as a bearer to the XML API of
  Cloud Storage. The endpoint is fixed in code, so no setting can send the
  token to another host. ``object_store_endpoint`` and the key fields are not
  read. Fence: ``tests/unit/test_object_store_gcs.py``.

**Sign-in of the s3 backend.** Two modes, chosen by the settings that are set:

* **Supabase** (production, staging). The seam signs in as the files user
  through Supabase Auth (``/auth/v1/token?grant_type=password``) and sends
  the JWT as the S3 session token. The access key field holds the project
  ref, and the secret field holds the anon key, as BH-4 does for the backup.
  Storage policies limit the files user to its own bucket. The JWT is cached
  and renewed five minutes before it expires.
* **A key pair** (a local MinIO, the tests). Only the two key fields. The
  seam refuses this mode on a Supabase endpoint, and whenever
  ``object_store_supabase_url`` is set, because a Supabase S3 access key opens
  every bucket of the project, the backups too (D108 part 3, H-271).

**The flag.** ``OBJECT_STORE_ENABLED``, default off. :func:`enabled` says
whether a caller may use the store. Each call raises
:class:`ObjectStoreDisabled` when it is off, so no caller writes by accident.

**Async.** boto3 is synchronous. Each call runs in a thread of the one pool of
this seam (:func:`_run`, :data:`POOL_THREADS` threads). The key check runs on
the caller's frame before the thread starts, so a refused key never reaches
the store.

**The pool is bounded, and it is not the default pool of asyncio** (STU-FILE
slice 2). The default pool holds about 6 threads on the production box, and
each ``asyncio.to_thread`` call of the process shares it. A store that does not
answer holds a thread until the read timeout (60 s). So with the default pool, a
few slow downloads made each other ``to_thread`` call of the gateway wait. Now
only the calls of this seam wait. Fence: ``test_object_store.py``
(``test_a_stalled_store_never_holds_the_default_thread_pool`` and
``test_the_seam_uses_its_own_thread_pool_only``).

No other module may import an S3 client. The fence greps the tree.
"""
from __future__ import annotations

import asyncio
import contextvars
import functools
import hashlib
import json
import re
import threading
import time
import urllib.parse
import urllib.request
import uuid
import weakref
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from acb_common import get_logger, get_settings

_log = get_logger("acb_common.object_store")

__all__ = [
    "Chunks",
    "ListedKey",
    "ObjectKeyRefused",
    "ObjectListStopped",
    "ObjectNotFound",
    "ObjectStoreDisabled",
    "ObjectStoreError",
    "ObjectTooLarge",
    "StoredObject",
    "check_key",
    "delete",
    "enabled",
    "get_bytes",
    "head",
    "iter_chunks",
    "list_keys",
    "new_key",
    "put_bytes",
    "put_file",
]

# ── Keys ──────────────────────────────────────────────────────────────────────

_ORG_RE = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"
_APP_RE = re.compile(r"^[a-z][a-z0-9_-]{1,31}$")
_SUFFIX_RE = re.compile(r"^\.[a-z0-9]{1,12}$")
_KEY_RE = re.compile(
    rf"^(?P<org>{_ORG_RE})/(?P<app>[a-z][a-z0-9_-]{{1,31}})/(?P<obj>[0-9a-f]{{32}}(?:\.[a-z0-9]{{1,12}})?)$"
)

_BACKENDS = ("s3", "gcs")
# Fixed on purpose: the bearer token of the VM goes to this host only.
_GCS_ENDPOINT = "https://storage.googleapis.com"
_GCS_TOKEN_URL = "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
_GCS_TOKEN_MARGIN_SECS = 300

_GET_BYTES_MAX = 64 * 1024 * 1024
_CHUNK = 1024 * 1024
# Renew the JWT when less than this is left, or half its life for a short one.
# botocore freezes the credentials of a call, so the token of a long part
# upload must outlive the upload: 900 s holds 512 MB at about 0.6 MB/s.
_TOKEN_MARGIN_SECS = 900


class ObjectStoreError(RuntimeError):
    """The store refused or failed a call. The message names no secret."""


class ObjectStoreDisabled(ObjectStoreError):
    """``OBJECT_STORE_ENABLED`` is off, or the store is not configured."""


class ObjectKeyRefused(ObjectStoreError):
    """The key is not well formed, or it belongs to another organization."""


class ObjectTooLarge(ObjectStoreError):
    """The object is larger than the cap of the call."""


class ObjectNotFound(ObjectStoreError):
    """No object at that key."""


class ObjectListStopped(ObjectStoreError):
    """The caller of :func:`list_keys` stopped it before its end."""


@dataclass(frozen=True)
class StoredObject:
    """What a put returns, and what :func:`head` reads."""

    key: str
    size: int
    content_type: str
    sha256: str | None = None


@dataclass(frozen=True)
class ListedKey:
    """One object of :func:`list_keys`: its key, and when the store wrote it."""

    key: str
    modified: datetime


def _backend(s: Any) -> str:
    """``s3`` (the default) or ``gcs``. Another value is returned as it is."""
    return str(getattr(s, "object_store_backend", "") or "s3").strip().lower()


def enabled() -> bool:
    """True when the flag is on and the store is configured. Fails closed."""
    try:
        s = get_settings()
    except Exception:
        return False
    if getattr(s, "object_store_enabled", False) is not True or not s.object_store_bucket:
        return False
    backend = _backend(s)
    if backend not in _BACKENDS:
        _log.warning("object_store.unknown_backend", backend=backend)
        return False
    return backend == "gcs" or bool(s.object_store_endpoint)


def _norm_org(value: object) -> str:
    org = str(value).strip().lower()
    if not re.fullmatch(_ORG_RE, org):
        raise ObjectKeyRefused("the organization id is not a UUID")
    return org


def _tenant(organization_id: str | None) -> str:
    """The organization of this call.

    The bound tenant wins. An explicit *organization_id* is for a job with no
    bound tenant. When both are present they must be equal, or the call is
    refused (review, 2026-10-20): the key check is the only isolation of the
    store, so it must not take its answer from the caller. With neither, the
    call is refused, as ``tenant_session`` refuses.
    """
    try:
        from acb_common.db import current_tenant
    except ImportError:  # pragma: no cover
        current_tenant = None  # type: ignore[assignment]
    bound = current_tenant() if current_tenant else None
    if bound and organization_id and _norm_org(organization_id) != _norm_org(bound):
        raise ObjectKeyRefused("organization_id differs from the bound tenant")
    org = bound or organization_id
    if not org:
        from acb_common.db import TenantUnbound

        raise TenantUnbound("the object store needs a tenant: bind one, or pass organization_id")
    return _norm_org(org)


def new_key(app: str, *, suffix: str = "", organization_id: str | None = None) -> str:
    """A new key ``<org>/<app>/<32 hex>[suffix]`` for the caller's tenant.

    *app* is a short slug (``tasks``, ``notes``, ``agents``). *suffix* is an
    optional lower-case extension such as ``.pdf``. The object id is random,
    so a file name from a member never becomes a key.
    """
    if not _APP_RE.fullmatch(app or ""):
        raise ObjectKeyRefused(f"app slug {app!r} is not allowed")
    if suffix and not _SUFFIX_RE.fullmatch(suffix):
        raise ObjectKeyRefused("the suffix must look like '.pdf'")
    return f"{_tenant(organization_id)}/{app}/{uuid.uuid4().hex}{suffix}"


def check_key(key: str, *, organization_id: str | None = None) -> str:
    """Return *key* when it is well formed and belongs to the caller's tenant.

    Raises :class:`ObjectKeyRefused` otherwise. This is the isolation of the
    store, so every read, head and delete calls it first.
    """
    m = _KEY_RE.fullmatch(key or "")
    if m is None:
        raise ObjectKeyRefused("the key is not an object store key")
    if m.group("org") != _tenant(organization_id):
        raise ObjectKeyRefused("the key belongs to another organization")
    return key


# ── Sign-in and the client ────────────────────────────────────────────────────


class _Credentials:
    """The credentials of the configured mode, with the JWT cached."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._token: str | None = None
        self._token_until = 0.0
        self._client: Any = None
        self._client_token: str | None = None
        self._client_config: tuple | None = None
        # Its own lock: the signer runs on the threads of a multipart upload.
        self._gcs_lock = threading.Lock()
        self._gcs_token: str | None = None
        self._gcs_token_until = 0.0

    def _gcs_access_token(self) -> str:
        """A token of the VM's service account, from the metadata server."""
        with self._gcs_lock:
            now = time.monotonic()
            if self._gcs_token and now < self._gcs_token_until:
                return self._gcs_token
            req = urllib.request.Request(_GCS_TOKEN_URL, headers={"Metadata-Flavor": "Google"})
            # No proxy: the metadata server is on the host, and the token
            # must not pass through anything else.
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            try:
                with opener.open(req, timeout=5) as resp:
                    payload = json.loads(resp.read().decode("utf-8"))
                token = str(payload.get("access_token") or "")
                ttl = float(payload.get("expires_in") or 0)
            except Exception as exc:
                raise ObjectStoreError(f"no token from the metadata server: {type(exc).__name__}") from None
            if not token:
                raise ObjectStoreError("the metadata server gave no token")
            self._gcs_token = token
            self._gcs_token_until = now + max(0.0, ttl - min(_GCS_TOKEN_MARGIN_SECS, ttl / 2))
            return token

    def _sign_gcs(self, request: Any, **_: Any) -> None:
        """Put the bearer on one request, each time it is sent.

        Returns None on purpose: a value from a ``before-send`` handler takes
        the place of the response.
        """
        if not request.url.startswith(_GCS_ENDPOINT + "/"):
            raise ObjectStoreError("refused to send the VM token to another host")
        request.headers["Authorization"] = f"Bearer {self._gcs_access_token()}"

    @staticmethod
    def _supabase_mode(s: Any) -> bool:
        return bool(s.object_store_auth_email and s.object_store_auth_password and s.object_store_supabase_url)

    @staticmethod
    def _refuse_project_key(s: Any) -> None:
        host = (urllib.parse.urlparse(s.object_store_endpoint).hostname or "").rstrip(".").lower()
        supabase_host = host.endswith((".supabase.co", ".supabase.in"))
        if (supabase_host or s.object_store_supabase_url) and not _Credentials._supabase_mode(s):
            raise ObjectStoreDisabled(
                "a Supabase endpoint needs the files user (D108). A project-wide S3 key is refused."
            )

    def _jwt(self, s: Any) -> str:
        now = time.monotonic()
        if self._token and now < self._token_until:
            return self._token
        url = s.object_store_supabase_url.rstrip("/") + "/auth/v1/token?grant_type=password"
        body = json.dumps({"email": s.object_store_auth_email, "password": s.object_store_auth_password}).encode()
        req = urllib.request.Request(
            url, data=body, method="POST",
            headers={"apikey": s.object_store_secret_access_key, "Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except Exception as exc:
            # The exception text can carry the URL, never the password.
            raise ObjectStoreError(f"the files user could not sign in: {type(exc).__name__}") from None
        token = str(payload.get("access_token") or "")
        if not token:
            raise ObjectStoreError("the files user got no token")
        ttl = float(payload.get("expires_in") or 3600)
        self._token = token
        self._token_until = now + max(0.0, ttl - min(_TOKEN_MARGIN_SECS, ttl / 2))
        return token

    def client(self) -> Any:
        """A boto3 S3 client for the current credentials. Thread-safe."""
        s = get_settings()
        if not enabled():
            raise ObjectStoreDisabled("the object store is off")
        gcs = _backend(s) == "gcs"
        if not gcs:
            self._refuse_project_key(s)
        import boto3
        from botocore import UNSIGNED
        from botocore.config import Config

        with self._lock:
            token = self._jwt(s) if not gcs and self._supabase_mode(s) else None
            config = (
                ("gcs", _GCS_ENDPOINT) if gcs
                else ("s3", s.object_store_endpoint, s.object_store_region, s.object_store_access_key_id)
            )
            if self._client is not None and self._client_token == token and self._client_config == config:
                return self._client
            common: dict[str, Any] = {
                "s3": {"addressing_style": "path"},
                # S3-compatible stores (Supabase, MinIO, Cloud Storage) do not
                # all take the CRC checksums botocore sends by default since
                # 1.36. A part upload then fails its check on read. Send and
                # check one only where the protocol asks for it.
                "request_checksum_calculation": "when_required",
                "response_checksum_validation": "when_required",
                "retries": {"max_attempts": 3, "mode": "standard"},
                "connect_timeout": 5,
                "read_timeout": 60,
            }
            if gcs:
                client = boto3.client(
                    "s3", endpoint_url=_GCS_ENDPOINT, region_name="auto",
                    # Unsigned: no AWS key is read from the box. The handler
                    # below puts the bearer of the VM on each request.
                    config=Config(signature_version=UNSIGNED, **common),
                )
                client.meta.events.register("before-send.s3", self._sign_gcs)
            else:
                client = boto3.client(
                    "s3",
                    endpoint_url=s.object_store_endpoint,
                    region_name=s.object_store_region or "us-east-1",
                    aws_access_key_id=s.object_store_access_key_id,
                    aws_secret_access_key=s.object_store_secret_access_key,
                    aws_session_token=token,
                    config=Config(signature_version="s3v4", **common),
                )
            self._client = client
            self._client_token = token
            self._client_config = config
            return self._client


_CREDS = _Credentials()


def _bucket() -> str:
    return get_settings().object_store_bucket


def _cap(max_bytes: int | None) -> int:
    limit = int(get_settings().object_store_max_object_mb) * 1024 * 1024
    return min(limit, max_bytes) if max_bytes else limit


def _code_of(exc: Exception) -> str:
    """The code of the store, or "". An error of the connection holds a
    ``response`` of None: the store gave no answer."""
    response = getattr(exc, "response", None) or {}
    return str(response.get("Error", {}).get("Code", ""))


def _missing(exc: Exception) -> bool:
    return _code_of(exc) in ("404", "NoSuchKey", "NotFound")


def _fail(op: str, exc: Exception) -> ObjectStoreError:
    code = _code_of(exc) or type(exc).__name__
    _log.warning("object_store.failed", op=op, code=code)
    return ObjectStoreError(f"the object store refused {op}: {code}")


# ── The thread pool ───────────────────────────────────────────────────────────

#: The threads of the pool of this seam. The serve route of Studio holds at most
#: 6 streams and the upload route at most 6 puts, and the close of a stream
#: that a client left takes a thread beside its read. A call past the bound
#: waits for a thread, and it holds no thread of another part of the process.
POOL_THREADS = 12

#: A thread starts only when a call needs it, so a store that is off costs none.
_POOL = ThreadPoolExecutor(max_workers=POOL_THREADS, thread_name_prefix="object-store")


def _start(fn: Callable[..., Any], *args: Any) -> asyncio.Future[Any]:
    """Start *fn* in a thread of :data:`_POOL`, with the context of the caller,
    as ``asyncio.to_thread`` does. Each call of this seam comes here."""
    context = contextvars.copy_context()
    return asyncio.get_running_loop().run_in_executor(
        _POOL, functools.partial(context.run, fn, *args))


async def _run(fn: Callable[..., Any], *args: Any) -> Any:
    """Run *fn* in a thread of :data:`_POOL` and answer its result."""
    return await _start(fn, *args)


# ── The calls ─────────────────────────────────────────────────────────────────


def _sync_put_bytes(key: str, data: bytes, content_type: str) -> StoredObject:
    try:
        _CREDS.client().put_object(Bucket=_bucket(), Key=key, Body=data, ContentType=content_type)
    except ObjectStoreError:
        raise
    except Exception as exc:
        raise _fail("put", exc) from None
    return StoredObject(key, len(data), content_type, hashlib.sha256(data).hexdigest())


async def put_bytes(
    app: str, data: bytes, *, content_type: str = "application/octet-stream",
    suffix: str = "", organization_id: str | None = None, max_bytes: int | None = None,
    key: str | None = None,
) -> StoredObject:
    """Store *data* under a new key of the caller's tenant, and return it.

    A put can fail after the store took the bytes. A caller that must then
    delete the object makes the *key* first, with :func:`new_key`. The key
    holds its suffix already, and it must be a key of *app*."""
    if not enabled():
        raise ObjectStoreDisabled("the object store is off")
    if len(data) > _cap(max_bytes):
        raise ObjectTooLarge(f"{len(data)} bytes is over the cap")
    if key is None:
        key = new_key(app, suffix=suffix, organization_id=organization_id)
    elif check_key(key, organization_id=organization_id).split("/")[1] != app:
        raise ObjectKeyRefused("the key belongs to another app")
    return await _run(_sync_put_bytes, key, data, content_type)


def _sync_put_file(key: str, path: Path, content_type: str) -> StoredObject:
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for block in iter(lambda: fh.read(_CHUNK), b""):
            digest.update(block)
    try:
        # upload_file splits a large file into parts by itself.
        _CREDS.client().upload_file(str(path), _bucket(), key, ExtraArgs={"ContentType": content_type})
    except ObjectStoreError:
        raise
    except Exception as exc:
        raise _fail("put", exc) from None
    return StoredObject(key, path.stat().st_size, content_type, digest.hexdigest())


async def put_file(
    app: str, path: str | Path, *, content_type: str = "application/octet-stream",
    suffix: str = "", organization_id: str | None = None, max_bytes: int | None = None,
) -> StoredObject:
    """Store a local file under a new key, in parts when it is large."""
    if not enabled():
        raise ObjectStoreDisabled("the object store is off")
    p = Path(path)
    if p.is_symlink() or not p.is_file():
        raise ObjectStoreError("the source is not a regular file")
    if p.stat().st_size > _cap(max_bytes):
        raise ObjectTooLarge(f"{p.stat().st_size} bytes is over the cap")
    key = new_key(app, suffix=suffix, organization_id=organization_id)
    return await _run(_sync_put_file, key, p, content_type)


def _sync_get(key: str, max_bytes: int) -> bytes:
    try:
        obj = _CREDS.client().get_object(Bucket=_bucket(), Key=key)
        if int(obj.get("ContentLength") or 0) > max_bytes:
            obj["Body"].close()
            raise ObjectTooLarge("the object is over the cap of get_bytes; use iter_chunks")
        # The store can also stop in the middle of the body.
        data = obj["Body"].read(max_bytes + 1)
        obj["Body"].close()
    except ObjectStoreError:
        raise
    except Exception as exc:
        if _missing(exc):
            raise ObjectNotFound("no object at that key") from None
        raise _fail("get", exc) from None
    if len(data) > max_bytes:
        raise ObjectTooLarge("the object is over the cap of get_bytes; use iter_chunks")
    return data


async def get_bytes(key: str, *, organization_id: str | None = None, max_bytes: int = _GET_BYTES_MAX) -> bytes:
    """The bytes at *key*. For a large object, use :func:`iter_chunks`."""
    if not enabled():
        raise ObjectStoreDisabled("the object store is off")
    check_key(key, organization_id=organization_id)
    return await _run(_sync_get, key, max_bytes)


def _sync_open(key: str, byte_range: tuple[int, int] | None) -> Any:
    kwargs: dict[str, Any] = {"Bucket": _bucket(), "Key": key}
    if byte_range is not None:
        start, end = byte_range
        if start < 0 or end < start:
            raise ObjectStoreError("the range is not valid")
        kwargs["Range"] = f"bytes={start}-{end}"
    try:
        return _CREDS.client().get_object(**kwargs)["Body"]
    except ObjectStoreError:
        raise
    except Exception as exc:
        if _missing(exc):
            raise ObjectNotFound("no object at that key") from None
        raise _fail("get", exc) from None


async def iter_chunks(
    key: str, *, organization_id: str | None = None, chunk_size: int = _CHUNK,
    byte_range: tuple[int, int] | None = None,
) -> Chunks:
    """Open the object at *key* and return an iterator of its chunks.

    *byte_range* is inclusive. Await this call itself: the flag, the tenant
    check and the open all run here, so a route turns a refusal or a missing
    object into a 403 or a 404 before it sends a status (review, 2026-10-20).
    Then iterate the result::

        chunks = await iter_chunks(key)
        return StreamingResponse(chunks)

    The open body of the store is a connection. :class:`Chunks` closes it at
    the end, at a fault, at :meth:`Chunks.aclose` (also before the first
    read), and when the iterator is dropped.
    """
    if not enabled():
        raise ObjectStoreDisabled("the object store is off")
    check_key(key, organization_id=organization_id)
    body = await _run(_sync_open, key, byte_range)
    return Chunks(body, chunk_size)


def _close_quietly(body: Any) -> None:
    """Close an open body, and swallow a fault: the caller is a close path."""
    try:
        body.close()
    except Exception as exc:  # a close never raises to its caller
        _log.warning("object_store.close_failed", code=type(exc).__name__)


class Chunks:
    """The chunks of one open object (STU-FILE Q7, slice 4 review).

    An async generator that never starts never runs its ``finally``. So a
    caller that drops the answer before the first chunk would leave the body
    of the store open. This iterator closes the body at the last chunk, at a
    fault or a cancel of a read, at :meth:`aclose` (also before the first
    read), and, as the last resort, when it is dropped (``weakref.finalize``).
    A second :meth:`aclose` does nothing. A fault of the close is logged and
    never raised, so the last chunk of a stream never fails on it.

    **The close never runs on the event loop.** A close waits for the lock of
    the buffer, and a read in flight holds that lock until the store answers
    (up to the read timeout of 60 s). So :meth:`aclose` hands the close to a
    thread of the pool of this seam, and a cancel of the caller does not stop
    it. :attr:`closing` is done when the body is closed, and so when no read is
    in flight. A close that waits for a thread never waits for ever: a read
    that holds the lock has a thread already, and a read with no thread yet
    holds no lock.
    """

    def __init__(self, body: Any, chunk_size: int) -> None:
        self._body = body
        self._chunk_size = chunk_size
        self._closed = False
        self._closing: asyncio.Future[None] | None = None
        # The callback names the body, never this object, so it can run. A
        # drop has no read in flight: a read keeps this object, and the end of
        # a read that a cancel stops goes through `aclose`, which detaches it.
        self._finalizer = weakref.finalize(self, _close_quietly, body)

    @property
    def closed(self) -> bool:
        """True once the close began. No read starts after it."""
        return self._closed

    @property
    def closing(self) -> asyncio.Future[None] | None:
        """The close that runs in a thread, or None before :meth:`aclose`."""
        return self._closing

    def __aiter__(self) -> Chunks:
        return self

    async def __anext__(self) -> bytes:
        if self._closed:
            raise StopAsyncIteration
        try:
            block = await _run(self._body.read, self._chunk_size)
        except BaseException:
            await self.aclose()
            raise
        if not block:
            await self.aclose()
            raise StopAsyncIteration
        return bytes(block)

    async def aclose(self) -> None:
        """Close the body of the store, in a thread. A second call does
        nothing. A fault of the close is logged, not raised. A cancel of the
        caller returns at once, and the thread still closes the body."""
        if self._closed:
            return
        self._closed = True
        # Before the thread starts: a drop of this object must not close the
        # body on the event loop.
        self._finalizer.detach()
        self._closing = _start(_close_quietly, self._body)
        await asyncio.shield(self._closing)


def _sync_list(prefix: str, token: str | None) -> tuple[list[tuple[str, Any]], str | None]:
    """One page of the list under *prefix*: each key with its time, and the
    token of the next page, or None at the end."""
    kwargs: dict[str, Any] = {"Bucket": _bucket(), "Prefix": prefix}
    if token is not None:
        kwargs["ContinuationToken"] = token
    try:
        page = _CREDS.client().list_objects_v2(**kwargs)
    except ObjectStoreError:
        raise
    except Exception as exc:
        raise _fail("list", exc) from None
    entries = [(str(o.get("Key") or ""), o.get("LastModified")) for o in page.get("Contents") or ()]
    if not page.get("IsTruncated"):
        return entries, None
    following = str(page.get("NextContinuationToken") or "")
    if not following or following == token:
        raise ObjectStoreError("the list of the object store stopped before its end")
    return entries, following


async def list_keys(app: str, *, organization_id: str | None = None,
                    stop: Callable[[], bool] | None = None) -> list[ListedKey]:
    """Each object of the app slug *app* of the caller's tenant (STU-FILE Q9).

    The prefix ``<org>/<app>/`` comes from the tenant check of this seam,
    never from text of the caller. So a list never holds a key of another
    organization or of another app, and a key of another shape is left out.

    It reads each page. A page that fails raises, so a list that stops in the
    middle never reads as a full one. *stop* is asked before each page, and a
    True raises :class:`ObjectListStopped`, so a job that the process stops
    does not read a long list to its end. It holds each key in memory, so it is
    for a background job and not for a request.
    """
    if not enabled():
        raise ObjectStoreDisabled("the object store is off")
    if not _APP_RE.fullmatch(app or ""):
        raise ObjectKeyRefused(f"app slug {app!r} is not allowed")
    org = _tenant(organization_id)
    found: list[ListedKey] = []
    token: str | None = None
    while True:
        if stop is not None and stop():
            raise ObjectListStopped("the list was stopped before its end")
        entries, token = await _run(_sync_list, f"{org}/{app}/", token)
        for key, modified in entries:
            m = _KEY_RE.fullmatch(key)
            if m is None or m.group("org") != org or m.group("app") != app:
                continue
            if not isinstance(modified, datetime) or modified.tzinfo is None:
                raise ObjectStoreError("the list of the object store gives no time of an object")
            found.append(ListedKey(key, modified))
        if token is None:
            return found


def _sync_head(key: str) -> StoredObject | None:
    try:
        meta = _CREDS.client().head_object(Bucket=_bucket(), Key=key)
    except ObjectStoreError:
        raise
    except Exception as exc:
        if _missing(exc):
            return None
        raise _fail("head", exc) from None
    return StoredObject(key, int(meta.get("ContentLength") or 0), str(meta.get("ContentType") or ""))


async def head(key: str, *, organization_id: str | None = None) -> StoredObject | None:
    """The size and type of the object at *key*, or ``None`` when it is gone."""
    if not enabled():
        raise ObjectStoreDisabled("the object store is off")
    check_key(key, organization_id=organization_id)
    return await _run(_sync_head, key)


def _sync_delete(key: str) -> None:
    try:
        _CREDS.client().delete_object(Bucket=_bucket(), Key=key)
    except ObjectStoreError:
        raise
    except Exception as exc:
        if _missing(exc):
            return
        raise _fail("delete", exc) from None


async def delete(key: str, *, organization_id: str | None = None) -> None:
    """Delete the object at *key*. A missing object is not an error."""
    if not enabled():
        raise ObjectStoreDisabled("the object store is off")
    check_key(key, organization_id=organization_id)
    await _run(_sync_delete, key)
