"""PATHS: a box with the passkey sign-in off keeps a way in (OPC-PK-1b, task 7028).

Spec: ``project-docs/specs/operator_passkey_signin.md`` §13.4 and threat T39.
Production takes ``main`` at the next release slot. So a slice that removes a
token source can lock the staff of a box out, with no flip.

⚠️ **This file reads the repo, and not a box.** The live values of a box are not
in the repo. The check by a person in §13.4 is the control, and this file is
the reminder. Slices OPC-PK-3a and OPC-PK-3b change it, and the reviewer of that
change reads §13.4.
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest

pytest.importorskip("fastapi")
from customer_console import operator_signin
from fastapi.testclient import TestClient

_ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize("word", [None, "off"])
def test_a_box_with_the_setting_off_keeps_a_way_in(monkeypatch, word) -> None:
    """With the setting off, the code knows a source for a named sign-in, and the
    old route asks that source."""
    monkeypatch.delenv("OPERATOR_PASSKEY_SIGNIN", raising=False)
    if word:
        monkeypatch.setenv("OPERATOR_PASSKEY_SIGNIN", word)
    assert operator_signin._TOKEN_SOURCES, "no token source is left for a named sign-in"
    assert operator_signin.token_source({}) in operator_signin._TOKEN_SOURCES
    # The source of the Metorite console. OPC-PK-3b removes it, after §13.4.
    assert operator_signin.SUPABASE_SOURCE in operator_signin._TOKEN_SOURCES

    asked: list[str] = []

    def refuses(token: str):
        asked.append(token)
        raise operator_signin.SigninRejected("no")

    monkeypatch.setattr(operator_signin, "introspect", lambda token, **_kw: refuses(token))
    from customer_console.main import app

    for source in sorted(operator_signin._TOKEN_SOURCES - {operator_signin.GOOGLE_SOURCE}):
        monkeypatch.setenv("OPERATOR_TOKEN_SOURCE", source)
        r = TestClient(app).post("/operators/session", json={"access_token": source})
        assert r.status_code == 401, r.text
    assert asked == ["supabase"]


def test_no_deploy_config_names_a_removed_token_source() -> None:
    """Each value that a config sets, or that its comment offers, is a source
    that the code knows."""
    files = [
        *sorted((_ROOT / "deploy" / "gcp").glob("*.conf")),
        _ROOT / "deploy" / "hostinger" / "customer_console.env.example",
        _ROOT / "deploy" / "hostinger" / "operator_console.env.example",
    ]
    assert len(files) >= 4
    named = re.compile(r"\b(?:AROH_)?OPERATOR_TOKEN_SOURCE=[\"']?([A-Za-z0-9_-]+)")
    assert named.findall('AROH_OPERATOR_TOKEN_SOURCE="google"') == ["google"]
    found = {
        (path.name, value) for path in files
        for value in named.findall(path.read_text(encoding="utf-8"))
    }
    assert found, "no file names a source, so this test reads nothing"
    assert not [f for f in found if f[1] not in operator_signin._TOKEN_SOURCES]
