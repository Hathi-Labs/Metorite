"""A pasted reference to a mail attachment, the hermetic half (task 5785).

The composer sends a copied attachment as an ``artifacts`` entry with the path
``email-attachment:<id>``. The gateway must read it through the owned fetch of
the download route, and never as a workspace path.

R7 fences named here:

* ``attref-split`` (:class:`TestTheSplit`). The prefix is the only mark, and the
  workspace refs keep their order.
* ``attref-one-reader`` (:class:`TestOneReader`). The send and the draft save
  both split the list before ``load_artifact_attachments``, and the bytes come
  from ``_fetch_owned_attachment`` and nowhere else.

The R8 half is ``test_email_attachment_refs_r8.py``.
"""
from __future__ import annotations

import inspect
import types

import pytest
from fastapi import HTTPException
from gateway.routes.email.automation import drafting
from gateway.routes.email.transport import attachments as att
from gateway.routes.email.transport import send


def _ref(path: str):
    return types.SimpleNamespace(path=path, name=None, agent=None)


class TestTheSplit:
    def test_the_prefix_marks_a_mail_attachment(self) -> None:
        ids, rest = att.split_email_attachment_refs([
            _ref("outputs/a.pdf"), _ref("email-attachment: 0f0f "), _ref("outputs/b.pdf"),
            _ref("email-attachment:1e1e")])
        assert ids == ["0f0f", "1e1e"]
        assert [r.path for r in rest] == ["outputs/a.pdf", "outputs/b.pdf"]

    def test_none_and_empty_give_nothing(self) -> None:
        assert att.split_email_attachment_refs(None) == ([], [])
        assert att.split_email_attachment_refs([]) == ([], [])

    def test_a_path_that_only_looks_like_it_stays_a_workspace_path(self) -> None:
        ids, rest = att.split_email_attachment_refs([_ref("outputs/email-attachment:x.pdf")])
        assert ids == [] and len(rest) == 1


class TestOneReader:
    def test_the_send_and_the_draft_split_before_the_workspace_reader(self) -> None:
        for fn, read in ((send.send_email, "owned_attachment_files("),
                         (drafting.upsert_draft, "_pasted_files(")):
            src = inspect.getsource(fn)
            assert "split_email_attachment_refs(" in src
            assert src.index("split_email_attachment_refs(") < src.index(read)
        assert "await owned_attachment_files(" in inspect.getsource(drafting._pasted_files)

    def test_the_bytes_come_through_the_one_owned_fetch(self) -> None:
        src = inspect.getsource(att.owned_attachment_files)
        assert "_fetch_owned_attachment(" in src
        assert "provider_session" not in src and "get_attachment" not in src

    async def test_too_many_ids_are_refused_before_any_read(self, monkeypatch) -> None:
        def _opened() -> None:  # pragma: no cover - must not run
            raise AssertionError("no session")

        monkeypatch.setattr(att, "_tenant_session", _opened)
        with pytest.raises(HTTPException) as e:
            await att.owned_attachment_files(
                types.SimpleNamespace(email="a@x.io", organization_id="o"),
                [f"id-{n}" for n in range(att.MAX_REFERENCED_FILES + 1)])
        assert e.value.status_code == 422


def test_non_uuid_id_is_404_not_500():
    import asyncio

    import pytest
    from fastapi import HTTPException
    from gateway.routes.email.transport.attachments import owned_attachment_files

    with pytest.raises(HTTPException) as e:
        asyncio.run(owned_attachment_files(object(), ["abc"]))
    assert e.value.status_code == 404
