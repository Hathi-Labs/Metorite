"""BC-OP-5: the replay mode of the fake Business Central server (§3.8.15.8).

``ReplayBc`` is the fake of ``bc_fake_server.py`` with one change: it answers
each GET from the files that ``recorder/record_bc.py`` wrote. It matches the
path as the reader sends it, and ``$skiptoken`` and ``$skip``, and nothing else of the
query, because a recorded filter is scrubbed. Two calls can read one entity
with two filters, so the answers of the call that runs now come first. One
call can do that too (a query), so its answers come in the order of the recording.

``replay`` runs each recorded tool call against it.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

REPO = Path(__file__).resolve().parents[2]
BRIDGE = REPO / "apps" / "connectors" / "tally_bridge"
for _p in (str(BRIDGE / "recorder"), str(BRIDGE)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import bc_scrub  # noqa: E402
from record_bc import PREFIX, _call  # noqa: E402
from tally_bridge.bc.credentials import BcCredential  # noqa: E402
from tally_bridge.bc.reader import BcClient  # noqa: E402
from tally_bridge.bc.reader.client import canonical_path  # noqa: E402
from tally_bridge.bc.tools import build_bc_server  # noqa: E402
from tally_bridge.bc.tools import server as bc_server  # noqa: E402
from tally_bridge.settings import Settings  # noqa: E402

from tests.unit.bc_fake_server import KEY, USER, FakeBc  # noqa: E402

RECORDED = BRIDGE / "fixtures" / "bc" / "recorded"

#: An error code that a real server may give and the tool still answers well:
#: a tool that needs API v2.0, a page that is not published, a service that is off.
EXPECTED_ERRORS = frozenset({"refused", "bc_page_missing", "bc_service_off"})


def labels(folder: Path) -> list[str]:
    """The label of each run that is recorded in *folder*."""
    if not folder.is_dir():
        return []
    return sorted(
        p.name[len(PREFIX) : -len("_facts.json")] for p in folder.glob(f"{PREFIX}*_facts.json")
    )


def load(folder: Path, label: str) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    facts = json.loads((folder / f"{PREFIX}{label}_facts.json").read_text(encoding="utf-8"))
    pattern = re.compile(re.escape(f"{PREFIX}{label}_") + r"\d{3}_\w+\.json")
    documents = [
        json.loads(p.read_text(encoding="utf-8"))
        for p in sorted(folder.glob(f"{PREFIX}*.json"))
        if pattern.fullmatch(p.name)
    ]
    return facts, documents


def _key(raw_path: str, query: str) -> tuple[bytes, str]:
    pairs = dict(parse_qsl(query, keep_blank_values=True))
    page = f"{pairs.get('$skiptoken', '')}/{pairs.get('$skip', '')}"
    return canonical_path(raw_path), page


class ReplayBc(FakeBc):
    """The fake, with the recorded answers of one run in place of its own."""

    def use(self, folder: Path, label: str) -> ReplayBc:
        self.facts, documents = load(folder, label)
        self.call = 0
        self.recorded: dict[tuple[bytes, str], dict[str, Any]] = {}
        self.by_call: dict[tuple[int, tuple[bytes, str]], list[dict[str, Any]]] = {}
        for document in documents:
            if document.get("variant"):  # the ``eq`` read is a fact, not a replay
                continue
            path, _, query = document["request"].partition("?")
            self.recorded.setdefault(_key(path, query), document)
            self.by_call.setdefault((document.get("call", -1), _key(path, query)), []).append(document)
        return self

    def _route(self, request: Request, raw_query: str) -> Response:
        raw_path = request.scope.get("raw_path", b"").decode("latin-1")
        key = _key(raw_path, raw_query)
        mine = self.by_call.get((self.call, key))
        if mine:  # the last answer stays for a read that comes again
            found = mine.pop(0) if len(mine) > 1 else mine[0]
        else:
            found = self.recorded.get(key)
        if found is None:
            return Response(status_code=404)
        body = found["body"]
        if body is None:
            return Response(status_code=found["status"])
        link = body.get("@odata.nextLink")
        if isinstance(link, str) and link.startswith(bc_scrub.HOST):
            # The configured server of the recording is this server now. A link
            # to another host stays, and the reader must refuse it.
            here = str(request.base_url).rstrip("/")
            body = {**body, "@odata.nextLink": here + link[len(bc_scrub.HOST) :]}
        return JSONResponse(body, found["status"])


async def replay(folder: Path, label: str) -> list[tuple[dict[str, Any], str, Any]]:
    """Each recorded tool call, run against the replay: the recorded call, the
    code of now and the answer of now.

    The scrub gives each number other digits, so the order of the rows is gone.
    The order check ran in the recording itself, and the replay leaves it out."""
    in_order, bc_server._in_order = bc_server._in_order, lambda keys: True
    fake = ReplayBc().use(folder, label)
    fake.start()
    try:
        settings = Settings(
            bc_url=fake.url,
            bc_instance=bc_scrub.INSTANCE,
            bc_tls="plain",
            allowed_companies=tuple(fake.facts["companies"]),
            calls_per_minute=600,
        ).validate()
        server = build_bc_server(BcClient(settings, BcCredential(USER, KEY)), settings)
        out = []
        for n, call in enumerate(fake.facts["calls"]):
            fake.call = n
            if call["variant"]:
                continue
            code, answer = await _call(server, call["tool"], call["args"])
            out.append((call, code, answer))
        return out
    finally:
        bc_server._in_order = in_order
        fake.stop()
