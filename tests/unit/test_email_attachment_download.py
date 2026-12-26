"""The attachment download goes through the ONE provider dance.

Found in the 2026-07-22 post-Phase-2 review: ``download_attachment`` was the
last provider call site that instantiated the provider RAW — it never called
``authenticate()`` (an expired access token just 401'd the download) and never
persisted rotated credentials (a refreshed token was silently dropped, so the
next request re-authed from a stale refresh token). These tests pin the
conversion to the shared sign-in so the seam can't quietly regress.

EM-T4a-4: ``provider_session`` keeps its session open across the provider. So
the fetch loads the provider in the session of the route, and ``core.signed_in_provider``
signs in and stores a rotated token after that session closed. The behaviour
fence is ``test_email_attachment_no_session_r8.py``.

Since WS-17 EM-T11 the download route and the text route share ONE owned
fetch, ``_fetch_owned_attachment``. So these fences read that helper, with the
same strings, and pin that each route calls it. Since review round 1 each
route opens the tenant session itself, OUTSIDE its ``try``, as the download
route did before EM-T11, and passes it to the helper.
"""
from __future__ import annotations

import ast
import inspect
import textwrap

from gateway.routes.email.transport import attachments as m


def test_download_signs_in_through_the_one_seam_not_a_raw_instantiate() -> None:
    # EM-T14b-2: the one inner fetch of both callers loads the provider.
    src = inspect.getsource(m._bytes_of_row)
    assert "_bytes_of_row(" in inspect.getsource(m._fetch_owned_attachment)
    assert "_provider_for_account(" in src and "_provider_for_account_any(" in src
    for provider_step in ("authenticate(", ".get_attachment(", "provider_session("):
        assert provider_step not in src, f"{provider_step} runs in the caller's session"
    for reader in (m._read_file, m._save_large, m.fetch_file_for_account):
        assert "signed_in_provider(" in inspect.getsource(reader), reader.__name__
        assert "authenticate(" not in inspect.getsource(reader), reader.__name__
    assert "_instantiate_provider" not in src, (
        "the attachment fetch went back to a raw provider instantiate — that "
        "skips authenticate() and drops rotated credentials"
    )
    # No hand-rolled credential handling either: the session owns the dance.
    assert "credentials_encrypted" not in src
    assert "decrypt" not in src


def test_download_commits_so_the_rotated_creds_land() -> None:
    """The persist only STAGES the credential UPDATE. The commit boundary is
    the tenant session's clean-exit commit (H2). A download that opened its
    session any other way would silently re-drop the token."""
    seam = inspect.getsource(m.signed_in_provider)
    assert "_tenant_session(" in seam and "_persist_rotated_creds(" in seam
    for route in (m.download_attachment, m.attachment_text):
        src = inspect.getsource(route)
        assert "_tenant_session(" in src, (
            f"{route.__name__} left the tenant-bound seam"
        )
        assert "_get_db(" not in src
    helper = inspect.getsource(m._fetch_owned_attachment)
    assert "_get_db(" not in helper
    assert "_tenant_session(" not in helper, (
        "the helper opens its own session again, so session faults land "
        "inside the route's try (review round 1)"
    )


def _session_blocks(fn: object) -> list[tuple[ast.AsyncWith, bool]]:
    """Each ``async with _tenant_session()`` of *fn*, and whether a ``try``
    holds it."""
    tree = ast.parse(textwrap.dedent(inspect.getsource(fn)))
    found: list[tuple[ast.AsyncWith, bool]] = []

    def walk(node: ast.AST, in_try: bool) -> None:
        for child in ast.iter_child_nodes(node):
            if isinstance(child, ast.AsyncWith) and any(
                isinstance(item.context_expr, ast.Call)
                and getattr(item.context_expr.func, "id", "") == "_tenant_session"
                for item in child.items
            ):
                found.append((child, in_try))
            walk(child, in_try or (isinstance(child, ast.Try) and bool(child.handlers)))

    walk(tree, False)
    return found


def test_each_route_opens_its_session_outside_its_try() -> None:
    """Review round 1, P1. A ``try`` with ``except Exception`` around the
    session turned ``TenantUnbound`` and a refused connect into this route's
    500 or 502. The behaviour fence is
    ``test_email_attachment_text.py::TestTheSessionFaultsReachTheHandlers``.

    WS-67 OA-3 (fix round 3): the text route holds TWO session blocks. One
    is the read with no OCR. The other is ``_fetch_alone``, the fetch of a
    read with OCR, which runs as a task in a session of its own. Each sits
    outside every ``try`` with handlers. The behaviour fence of the OCR one
    is ``test_attachment_ocr.py::TestTheSessionFaultsWithOcr``."""
    for route, count in ((m.download_attachment, 1), (m.attachment_text, 2)):
        blocks = _session_blocks(route)
        assert len(blocks) == count, (route.__name__, len(blocks))
        for _block, in_try in blocks:
            assert in_try is False, f"{route.__name__} opens a session inside a try"


def test_download_requires_auth() -> None:
    """A refused sign-in is HTTP 401. An interactive download must not fall
    through to a None-content response."""
    src = inspect.getsource(m.signed_in_provider)
    assert "if not await provider.authenticate():" in src and "status_code=401" in src


def test_both_routes_fetch_through_the_one_helper() -> None:
    """EM-T11: no second copy of the ownership query, the cache or the
    provider call. Each route calls the helper, and neither route body holds
    SQL, a provider session or a Redis call of its own."""
    for route in (m.download_attachment, m.attachment_text):
        src = inspect.getsource(route)
        assert "_fetch_owned_attachment(" in src, route.__name__
        for own in ("provider_session(", "signed_in_provider(", "get_tenant_redis(", "email_attachments"):
            assert own not in src, (route.__name__, own)
