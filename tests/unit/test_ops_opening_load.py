"""The CSV parse of the opening-stock loader (WS-OPS OPM-1d, task 4611). Hermetic.

Spec: ``project-docs/specs/operations_apps.md`` §5.8. Code:
``gateway/studio/ops_opening_load.py``. The R8 half is
``test_ops_opening_load_r8.py``. The CLI refuses an org that ``OPS_APPS_ORGS``
does not list, and a bad file, before it opens a database.
"""

from __future__ import annotations

from decimal import Decimal

import pytest
from acb_common import get_settings
from gateway.studio import ops_opening_load as loader

HEAD = "sku,name,hsn_sac,gst_rate,unit,location,qty,rate\n"
GOOD = "A-1,Bolt,7318,18,NOS,Main,10,2.50\n"


def _refused(text: str, **kw: str) -> loader.LoadRefused:
    with pytest.raises(loader.LoadRefused) as got:
        loader.parse(text, **kw)
    return got.value


def test_a_good_row_parses_in_paise() -> None:
    (row,) = loader.parse(HEAD + GOOD)
    assert (row.sku, row.qty, row.rate_minor, row.batch) == ("A-1", Decimal(10), 250, None)
    (row,) = loader.parse(HEAD + "A-1,Bolt,7318,18,NOS,Main,1.5,250\n", rate_in="paise")
    assert row.rate_minor == 250


@pytest.mark.parametrize("bad,code", [
    ("A-1,Bolt,73,18,NOS,Main,1,1\n", "hsn_sac_invalid"),
    ("A-1,Bolt,7318,17,NOS,Main,1,1\n", "gst_rate_invalid"),
    ("A-1,Bolt,7318,18,XYZ,Main,1,1\n", "unit_invalid"),
    ("A-1,Bolt,7318,18,NOS,Main,0,1\n", "qty_invalid"),
    ("A-1,Bolt,7318,18,NOS,Main,1.0001,1\n", "qty_invalid"),
    ("A-1,Bolt,7318,18,NOS,Main,1,1.234\n", "rate_invalid"),
    ("A-1,Bolt,7318,18,NOS,Main,1,-1\n", "rate_invalid"),
    ("A-1,,7318,18,NOS,Main,1,1\n", "bad_row"),
    ("A-1,Bolt,7318,18,NOS,Main,1\n", "bad_row"),
])
def test_a_bad_row_refuses_with_its_code_and_its_row(bad: str, code: str) -> None:
    got = _refused(HEAD + GOOD + bad)
    assert (got.code, got.row) == (code, 2)
    assert "A-1" not in got.message


def test_the_file_shape_refuses() -> None:
    assert _refused("").code == "empty_file"
    assert _refused(HEAD).code == "empty_file"
    assert _refused("sku,name\nA,B\n").code == "bad_header"
    assert _refused(HEAD.replace("rate", "price") + GOOD).code == "bad_header"
    assert _refused(HEAD.strip() + ",batch\n" + GOOD.strip() + ",B7\n").code == "batch_unsupported"


def test_a_sku_with_two_sets_of_facts_or_twice_at_one_place_refuses() -> None:
    assert _refused(HEAD + GOOD + "A-1,Other,7318,18,NOS,Bin,1,1\n").code == "sku_conflict"
    assert _refused(HEAD + GOOD + GOOD).code == "duplicate_line"
    assert len(loader.parse(HEAD + GOOD + GOOD.replace("Main", "Bin"))) == 2


def test_the_cli_refuses_an_org_that_the_flag_does_not_list(tmp_path, monkeypatch, capsys) -> None:
    import importlib.util
    from pathlib import Path

    path = Path(__file__).resolve().parents[2] / "scripts" / "ops_opening_load.py"
    spec = importlib.util.spec_from_file_location("ops_opening_load_cli", path)
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    monkeypatch.setattr(get_settings(), "ops_apps_orgs", "")
    file = tmp_path / "s.csv"
    file.write_text(HEAD + GOOD, encoding="utf-8")
    code = cli.main(["--org", "11111111-1111-1111-1111-111111111111", "--member", "a@b.test",
                     "--file", str(file), "--dry-run"])
    assert code == 1
    assert "org_not_open" in capsys.readouterr().out
