"""AROH-6 — the GCS backend of the object store (task 4243).

Seam: ``packages/acb_common/acb_common/object_store.py``. The S3 backend and
the key rules are fenced by ``tests/unit/test_object_store.py``.

A fake of the two Google endpoints runs in this process: the metadata server
that gives the VM's token, and the XML API of Cloud Storage. The client is the
real boto3 client, so the tests see each header that goes on the wire. They do
not prove that Google accepts a request: a live round trip on a bucket does
that, and it is still to do (AROH-6 on task 4243).
"""
from __future__ import annotations

import hashlib
import json
import threading
import urllib.parse
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from acb_common import env_guard, get_settings
from acb_common import object_store as store
from acb_common.db import bind_tenant, release_tenant
from acb_common.settings import Settings

ORG_A = "5150aaaa-0000-4000-8000-0000000000a1"
ORG_B = "5150bbbb-0000-4000-8000-0000000000b2"
BUCKET = "aroh-files-test"
TOKEN_PATH = "/computeMetadata/v1/instance/service-accounts/default/token"


class _Fake(ThreadingHTTPServer):
    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), _Handler)
        self.objects: dict[str, tuple[bytes, str]] = {}
        self.parts: dict[str, dict[int, bytes]] = {}
        self.types: dict[str, str] = {}
        self.storage_headers: list[dict[str, str]] = []
        self.lists: list[dict[str, list[str]]] = []
        self.list_status = 200
        self.tokens_given = 0
        self.token_ttl = 3600

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}"


class _Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: _Fake

    def log_message(self, *args: object) -> None:
        pass

    def _reply(self, status: int, body: bytes = b"", **headers: str) -> None:
        self.send_response(status)
        headers.setdefault("Content_Length", str(len(body)))
        for name, value in headers.items():
            self.send_header(name.replace("_", "-"), value)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _missing(self) -> None:
        self._reply(404, b"<Error><Code>NoSuchKey</Code></Error>", Content_Type="application/xml")

    def _body(self) -> bytes:
        return self.rfile.read(int(self.headers.get("Content-Length") or 0))

    def _route(self) -> tuple[str, dict[str, list[str]]]:
        self.server.storage_headers.append({k.lower(): v for k, v in self.headers.items()})
        url = urllib.parse.urlsplit(self.path)
        return urllib.parse.unquote(url.path), urllib.parse.parse_qs(url.query, keep_blank_values=True)

    def do_PUT(self) -> None:
        path, query = self._route()
        data = self._body()
        if "uploadId" in query:
            self.server.parts[query["uploadId"][0]][int(query["partNumber"][0])] = data
        else:
            self.server.objects[path] = (data, self.headers.get("Content-Type", ""))
        self._reply(200, ETag=f'"{hashlib.md5(data).hexdigest()}"')

    def do_POST(self) -> None:
        path, query = self._route()
        self._body()
        if "uploads" in query:
            upload = uuid.uuid4().hex
            self.server.parts[upload] = {}
            self.server.types[upload] = self.headers.get("Content-Type", "")
            xml = f"<InitiateMultipartUploadResult><UploadId>{upload}</UploadId></InitiateMultipartUploadResult>"
        else:
            upload = query["uploadId"][0]
            parts = self.server.parts.pop(upload)
            self.server.objects[path] = (b"".join(parts[n] for n in sorted(parts)), self.server.types[upload])
            xml = "<CompleteMultipartUploadResult><ETag>x</ETag></CompleteMultipartUploadResult>"
        self._reply(200, xml.encode(), Content_Type="application/xml")

    def do_GET(self) -> None:
        if self.path == TOKEN_PATH:
            if self.headers.get("Metadata-Flavor") != "Google":
                self._reply(403)
                return
            self.server.tokens_given += 1
            body = {"access_token": f"fake-token-{self.server.tokens_given}", "expires_in": self.server.token_ttl}
            self._reply(200, json.dumps(body).encode(), Content_Type="application/json")
            return
        path, query = self._route()
        if query.get("list-type") == ["2"]:
            self._list(path, query)
            return
        if path not in self.server.objects:
            self._missing()
            return
        data, content_type = self.server.objects[path]
        byte_range = self.headers.get("Range")
        if byte_range:
            start, end = (int(x) for x in byte_range.removeprefix("bytes=").split("-"))
            part = data[start : end + 1]
            self._reply(206, part, Content_Type=content_type, Content_Range=f"bytes {start}-{end}/{len(data)}")
            return
        self._reply(200, data, Content_Type=content_type)

    def _list(self, bucket: str, query: dict[str, list[str]]) -> None:
        """The list of Cloud Storage: its XML, one key on each page."""
        self.server.lists.append(query)
        if self.server.list_status != 200:
            self._reply(self.server.list_status, b"<Error><Code>AccessDenied</Code></Error>",
                        Content_Type="application/xml")
            return
        prefix = query["prefix"][0]
        root = bucket.rstrip("/") + "/"
        keys = sorted(p.removeprefix(root) for p in self.server.objects
                      if p.removeprefix(root).startswith(prefix))
        at = int((query.get("continuation-token") or ["0"])[0])
        item = "".join(f"<Contents><Key>{urllib.parse.quote(k)}</Key><LastModified>"
                       "2026-12-01T10:00:00.000Z</LastModified><Size>1</Size></Contents>"
                       for k in keys[at:at + 1])
        more = at + 1 < len(keys)
        following = f"<NextContinuationToken>{at + 1}</NextContinuationToken>" if more else ""
        xml = (f"<ListBucketResult><IsTruncated>{str(more).lower()}</IsTruncated>"
               f"<EncodingType>url</EncodingType>{following}{item}</ListBucketResult>")
        self._reply(200, xml.encode(), Content_Type="application/xml")

    def do_HEAD(self) -> None:
        path, _ = self._route()
        if path not in self.server.objects:
            self._reply(404)
            return
        data, content_type = self.server.objects[path]
        self._reply(200, Content_Type=content_type, Content_Length=str(len(data)))

    def do_DELETE(self) -> None:
        path, _ = self._route()
        self.server.objects.pop(path, None)
        self._reply(204)


@pytest.fixture
def fake():
    server = _Fake()
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)


@pytest.fixture
def cfg(monkeypatch: pytest.MonkeyPatch, fake: _Fake):
    """The gcs backend, pointed at the fake. The S3 fields hold traps."""
    s = get_settings()
    for name, value in {
        "object_store_enabled": True,
        "object_store_backend": "gcs",
        "object_store_bucket": BUCKET,
        "object_store_endpoint": "http://127.0.0.1:1",
        "object_store_access_key_id": "must-not-be-sent",
        "object_store_secret_access_key": "must-not-be-sent",
        "object_store_supabase_url": "",
        "object_store_auth_email": "",
        "object_store_auth_password": "",
        "object_store_max_object_mb": 512,
    }.items():
        monkeypatch.setattr(s, name, value)
    monkeypatch.setattr(store, "_CREDS", store._Credentials())
    monkeypatch.setattr(store, "_GCS_ENDPOINT", fake.url)
    monkeypatch.setattr(store, "_GCS_TOKEN_URL", fake.url + TOKEN_PATH)
    return s


@pytest.fixture
def org_a():
    token = bind_tenant(ORG_A)
    try:
        yield ORG_A
    finally:
        release_tenant(token)


def _check_headers(fake: _Fake) -> None:
    assert fake.storage_headers, "no request reached the store"
    for headers in fake.storage_headers:
        assert headers["authorization"].startswith("Bearer fake-token-"), headers
        # Cloud Storage refuses AWS headers on a request with a Google token.
        assert not [h for h in headers if h.startswith("x-amz-")], headers
        assert "must-not-be-sent" not in json.dumps(headers)


def test_the_backend_is_s3_by_default() -> None:
    assert Settings.model_fields["object_store_backend"].default == "s3"
    assert Settings.model_fields["object_store_enabled"].default is False


def test_the_token_goes_to_google_only() -> None:
    assert store._GCS_ENDPOINT == "https://storage.googleapis.com"
    assert store._GCS_TOKEN_URL.startswith("http://metadata.google.internal/")

    class _Request:
        def __init__(self) -> None:
            self.url = "https://evil.example/bucket/key"
            self.headers: dict[str, str] = {}

    request = _Request()
    with pytest.raises(store.ObjectStoreError, match="another host"):
        store._Credentials()._sign_gcs(request)
    request.url = "https://storage.googleapis.com.evil.example/b/k"
    with pytest.raises(store.ObjectStoreError, match="another host"):
        store._Credentials()._sign_gcs(request)
    assert request.headers == {}


def test_enabled_for_each_backend(monkeypatch: pytest.MonkeyPatch, cfg) -> None:
    monkeypatch.setattr(cfg, "object_store_endpoint", "")
    assert store.enabled(), "gcs needs the bucket only"
    monkeypatch.setattr(cfg, "object_store_backend", " GCS ")
    assert store.enabled()
    for backend in ("s3", ""):
        monkeypatch.setattr(cfg, "object_store_backend", backend)
        assert not store.enabled(), "s3 still needs an endpoint"
    monkeypatch.setattr(cfg, "object_store_endpoint", "http://127.0.0.1:1")
    monkeypatch.setattr(cfg, "object_store_backend", "gsc")
    assert not store.enabled(), "an unknown backend turns the store off"
    monkeypatch.setattr(cfg, "object_store_backend", "gcs")
    monkeypatch.setattr(cfg, "object_store_bucket", "")
    assert not store.enabled()
    monkeypatch.setattr(cfg, "object_store_bucket", BUCKET)
    monkeypatch.setattr(cfg, "object_store_enabled", False)
    assert not store.enabled()


async def test_put_get_head_range_delete(fake: _Fake, cfg, org_a) -> None:
    put = await store.put_bytes("tasks", b"hello cloud storage", content_type="text/plain", suffix=".txt")
    assert list(fake.objects) == [f"/{BUCKET}/{put.key}"]
    assert await store.get_bytes(put.key) == b"hello cloud storage"
    meta = await store.head(put.key)
    assert meta is not None and meta.size == 19 and meta.content_type == "text/plain"
    part = b"".join([c async for c in await store.iter_chunks(put.key, byte_range=(6, 10))])
    assert part == b"cloud"
    await store.delete(put.key)
    assert await store.head(put.key) is None
    with pytest.raises(store.ObjectNotFound):
        await store.get_bytes(put.key)
    _check_headers(fake)


async def test_a_large_file_goes_up_in_parts(fake: _Fake, cfg, org_a, tmp_path) -> None:
    data = bytes(range(256)) * (9 * 4096)  # 9 MiB, over the 8 MiB part size
    big = tmp_path / "audio.webm"
    big.write_bytes(data)
    put = await store.put_file("notes", big, content_type="audio/webm", suffix=".webm")
    assert fake.objects[f"/{BUCKET}/{put.key}"] == (data, "audio/webm")
    assert len(fake.storage_headers) >= 4, "a multipart upload is start, parts and complete"
    _check_headers(fake)


async def test_the_tenant_check_binds_the_gcs_backend_too(fake: _Fake, cfg, org_a) -> None:
    with pytest.raises(store.ObjectKeyRefused):
        await store.get_bytes(f"{ORG_B}/tasks/{'a' * 32}")
    assert fake.storage_headers == [] and fake.tokens_given == 0


async def test_the_list_of_one_tenant_and_one_app(fake: _Fake, cfg, org_a) -> None:
    """STU-FILE Q9. The list reads each page, with the bearer of the VM on each
    one, and it holds no key of another org or app."""
    mine = sorted([(await store.put_bytes("studio-files", b"x")).key for _ in range(3)])
    await store.put_bytes("tasks", b"another app")
    fake.objects[f"/{BUCKET}/{ORG_B}/studio-files/{'b' * 32}"] = (b"theirs", "")
    listed = await store.list_keys("studio-files")
    assert [k.key for k in listed] == mine
    assert {k.modified.isoformat() for k in listed} == {"2026-12-01T10:00:00+00:00"}
    assert len(fake.lists) == 3
    assert {q["prefix"][0] for q in fake.lists} == {f"{ORG_A}/studio-files/"}
    _check_headers(fake)


async def test_a_refused_list_is_a_store_error_and_never_an_empty_list(
        fake: _Fake, cfg, org_a) -> None:
    await store.put_bytes("studio-files", b"x")
    for status in (403, 404, 500):
        fake.list_status = status
        with pytest.raises(store.ObjectStoreError):
            await store.list_keys("studio-files")


async def test_one_token_serves_many_calls_and_is_renewed(fake: _Fake, cfg, org_a) -> None:
    put = await store.put_bytes("tasks", b"x")
    await store.head(put.key)
    await store.get_bytes(put.key)
    assert fake.tokens_given == 1
    store._CREDS._gcs_token_until = 0.0  # the token is near its end
    await store.head(put.key)
    assert fake.tokens_given == 2
    assert fake.storage_headers[-1]["authorization"] == "Bearer fake-token-2"


async def test_no_metadata_server_is_a_store_error(monkeypatch, fake: _Fake, cfg, org_a) -> None:
    monkeypatch.setattr(store, "_GCS_TOKEN_URL", "http://127.0.0.1:1" + TOKEN_PATH)
    with pytest.raises(store.ObjectStoreError, match="metadata server"):
        await store.put_bytes("tasks", b"x")
    assert fake.storage_headers == [], "no request goes out with no token"


def test_a_tenant_cannot_write_the_platform_mail_or_store_settings() -> None:
    for name in ("MAIL_TRANSPORT", "MAIL_SMTP_HOST", "MAIL_SMTP_PORT", "OBJECT_STORE_BACKEND"):
        assert env_guard.is_platform_env(name), name
