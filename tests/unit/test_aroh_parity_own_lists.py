"""A list that each deployment fills itself never comes from Metorite.

The parity files of Aroh are a copy of the flags of Metorite production
(``scripts/aroh_parity_snapshot.py``). Some lists name the organizations of one
deployment. The snapshot skips them, and the five settings files below hold no
line of them.
"""
from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
OWN_LISTS = ("AGENT_REGISTRY_ORGS",)
ENV_FILES = (
    "deploy/gcp/parity/metorite_flags.env",
    "deploy/gcp/parity/decide.env",
    "deploy/gcp/parity/agent_edge.env",
    "deploy/gcp/env/app.env.template",
    "deploy/gcp/env/agent_edge.env.template",
)


def _snapshot():
    spec = importlib.util.spec_from_file_location(
        "aroh_parity_snapshot", ROOT / "scripts" / "aroh_parity_snapshot.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.mark.parametrize("name", OWN_LISTS)
@pytest.mark.parametrize("value", ["*", "", "11111111-1111-4111-8111-111111111111"])
def test_the_snapshot_skips_the_list(name: str, value: str) -> None:
    """Mutation: take the name out of EXCLUDED -> red for ``*``."""
    where, reason = _snapshot().classify(name, value)
    assert where == "skip"
    assert reason


@pytest.mark.parametrize("name", OWN_LISTS)
@pytest.mark.parametrize("path", ENV_FILES)
def test_no_file_sets_the_list(name: str, path: str) -> None:
    """Mutation: put the line back into a file -> red."""
    text = (ROOT / path).read_text(encoding="utf-8")
    assert not re.search(rf"(?m)^\s*(export\s+)?{name}\s*=", text)
