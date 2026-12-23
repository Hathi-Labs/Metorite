"""Seats for an org whose Console slug and tenant slug differ (task 6417).

On aroh.si on 2026-12-21, no seat route worked for Dewin:

* The operator console (People & seats) answered 404 "no organization
  'dewin'". Dewin's tenant org is the first org of the box, with the slug
  ``default``. Its Console org is the org of the org key, with the slug
  ``dewin``. The gateway member doors found the tenant org by the Console slug
  only. ``GATEWAY_OPERATOR_ORG_ALIASES`` now maps that Console slug to the
  tenant org id, from a server setting (R11).
* The app's Seats tab showed "Seats are managed by this organization's
  founder" to the owner. The box key had no ``seat_admin``, so the Console
  answered 403 on every seat call. ``cc_key.sh`` now asks for it.

Three parts:

* the alias map, as a pure function, and the Metorite path (no setting) is
  the exact slug lookup of before;
* the two member doors against a REAL Postgres (R8): a Console slug that the
  deployment aliases seats a person in the aliased org; with no alias it is
  the 404 of before; an alias to an org that does not exist is a 404 that
  writes nothing;
* the Aroh settings carry both halves to the box.
"""
from __future__ import annotations

import re
import uuid
from pathlib import Path

import pytest

pytest.importorskip("fastapi")

import acb_auth.offboard as offboard
from fastapi import HTTPException

from tests.unit._tenant_ladder import tenant_engine_scope
from tests.unit.test_h3_rls_promotion_rehearsal import (  # noqa: F401
    _DB_GATE,
    promoted,
)
from tests.unit.test_operator_member_add import (  # noqa: F401
    _add,
    _address,
    _dsn,
    _roles,
    _row,
    world,
)

ROOT = Path(__file__).resolve().parents[2]
GCP = ROOT / "deploy" / "gcp"
DEWIN_TENANT = "ecdb2d7b-c865-433b-80ad-ec791f89c422"


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


# ── The alias map ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("raw", [None, "", "   ", "none"])
def test_no_setting_is_an_empty_map(monkeypatch, raw) -> None:
    from gateway.routes import operator as op

    if raw is None:
        monkeypatch.delenv("GATEWAY_OPERATOR_ORG_ALIASES", raising=False)
    else:
        monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", raw)
    assert op._operator_org_aliases() == {}


def test_the_map_reads_comma_and_semicolon_lists(monkeypatch) -> None:
    from gateway.routes import operator as op

    other = str(uuid.uuid4())
    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"dewin={DEWIN_TENANT}; acme-co={other}")
    assert op._operator_org_aliases() == {"dewin": DEWIN_TENANT, "acme-co": other}
    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"dewin={DEWIN_TENANT},acme-co={other}")
    assert op._operator_org_aliases() == {"dewin": DEWIN_TENANT, "acme-co": other}


@pytest.mark.parametrize("bad", [
    "dewin", "dewin=", "=" + DEWIN_TENANT, "Dewin=" + DEWIN_TENANT,
    "dewin=" + DEWIN_TENANT.upper(), "dewin=not-a-uuid", "*=" + DEWIN_TENANT,
    "-dewin=" + DEWIN_TENANT, "de win=" + DEWIN_TENANT,
])
def test_a_malformed_entry_is_dropped_never_guessed(monkeypatch, bad) -> None:
    from gateway.routes import operator as op

    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", bad)
    assert "dewin" not in op._operator_org_aliases()
    assert "Dewin" not in op._operator_org_aliases()


async def test_with_no_alias_the_lookup_is_the_exact_slug_lookup(monkeypatch) -> None:
    """Metorite: no setting, so the door asks ``organization_id_for_slug``
    with the trimmed slug, once, and returns its answer as it is."""
    from gateway.routes import operator as op

    monkeypatch.delenv("GATEWAY_OPERATOR_ORG_ALIASES", raising=False)
    asked: list[str] = []

    async def _org_for(slug: str):
        asked.append(slug)
        return "11111111-1111-1111-1111-111111111111" if slug == "acme" else None

    monkeypatch.setattr(offboard, "organization_id_for_slug", _org_for)
    assert await op._member_door_org_id("  acme ") == "11111111-1111-1111-1111-111111111111"
    assert await op._member_door_org_id("ACME") is None
    assert asked == ["acme", "ACME"]


async def test_an_alias_for_another_slug_changes_nothing(monkeypatch) -> None:
    from gateway.routes import operator as op

    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"dewin={DEWIN_TENANT}")
    asked: list[str] = []

    async def _org_for(slug: str):
        asked.append(slug)
        return None

    monkeypatch.setattr(offboard, "organization_id_for_slug", _org_for)
    assert await op._member_door_org_id("acme") is None
    assert asked == ["acme"]


def test_only_the_member_doors_read_the_alias() -> None:
    """The purge, the rename and the form doors keep the exact slug lookup.
    A purge by an alias would be a second name for a destructive act. The
    make-owner door (task 6438) is a member door, so it reads the alias."""
    src = _read(ROOT / "apps" / "services" / "gateway" / "gateway" / "routes" / "operator.py")
    users = re.findall(r"await _member_door_org_id\(slug\)", src)
    assert len(users) == 3
    for door in (
        "add_organization_member",
        "remove_organization_member",
        "make_organization_owner",
    ):
        body = src[src.index(f"async def {door}("):]
        body = body[: body.index("\n@router.", 1) if "\n@router." in body else len(body)]
        assert "_member_door_org_id(slug)" in body, door
    for door in ("purge_organization", "rename_organization", "_form_org"):
        body = src[src.index(f"def {door}("):]
        body = body[: body.index("\n@router.", 1)]
        assert "_member_door_org_id" not in body, door


def test_the_landing_the_sweep_and_the_doors_read_one_map() -> None:
    """SGN-1: one function parses the setting, and no other file reads it."""
    from acb_auth import console_resolve, org_aliases
    from gateway.routes import operator as op

    assert op._operator_org_aliases is org_aliases.console_org_aliases
    assert console_resolve.console_org_aliases is org_aliases.console_org_aliases
    readers = sorted(
        str(p.relative_to(ROOT)) for base in ("apps", "packages", "scripts")
        for p in (ROOT / base).rglob("*.py")
        if "node_modules" not in p.parts and ".venv" not in p.parts
        and re.search(r'environ[^\n]*GATEWAY_OPERATOR_ORG_ALIASES', _read(p))
    )
    assert readers == ["packages/acb_auth/acb_auth/org_aliases.py"]


# ── The member doors on a real Postgres (R8) ────────────────────────────────


@_DB_GATE
async def test_the_console_slug_seats_the_person_in_the_aliased_org(world, monkeypatch) -> None:
    """The Dewin case: the Console slug is not a tenant slug, and the alias
    names the tenant org. The person becomes an active member THERE."""
    console_slug = f"dewin-{uuid.uuid4().hex[:6]}"
    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"{console_slug}={world.org_a}")
    a = _address("dewin")
    world.made.append(a)
    out = await _add(world, a, slug=console_slug)
    assert out == {"email": a, "created": True, "status": "active", "roles": ["member"]}
    assert _row(world, a)["org"] == world.org_a
    assert _roles(world, a) == ["member"]
    assert world.hops["status"] == [{"email": a, "org_id": world.org_a, "status": "active"}]


@_DB_GATE
async def test_the_alias_wins_over_a_tenant_slug_of_the_same_name(world, monkeypatch) -> None:
    """``h3rls-b`` is a tenant slug of org B. An alias of it to org A is the
    deployment's explicit word, so the seat lands in org A."""
    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"h3rls-b={world.org_a}")
    a = _address("wins")
    world.made.append(a)
    await _add(world, a, slug="h3rls-b")
    assert _row(world, a)["org"] == world.org_a


@_DB_GATE
async def test_without_the_alias_the_console_slug_is_the_404_of_before(world, monkeypatch) -> None:
    monkeypatch.delenv("GATEWAY_OPERATOR_ORG_ALIASES", raising=False)
    a = _address("noalias")
    world.made.append(a)
    with pytest.raises(HTTPException) as err:
        await _add(world, a, slug="dewin")
    assert err.value.status_code == 404
    assert err.value.detail == "no organization 'dewin'"
    assert _row(world, a) is None
    assert world.hops["audit"] == []


@_DB_GATE
async def test_an_alias_to_an_org_that_does_not_exist_is_404_and_writes_nothing(world, monkeypatch) -> None:
    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"dewin={uuid.uuid4()}")
    a = _address("ghost")
    world.made.append(a)
    with pytest.raises(HTTPException) as err:
        await _add(world, a, slug="dewin")
    assert err.value.status_code == 404
    assert _row(world, a) is None
    assert world.hops["mirrors"] == [] and world.hops["audit"] == []


@_DB_GATE
async def test_the_remove_door_finds_the_aliased_org(world, monkeypatch) -> None:
    """The remove door uses the same lookup. An address with no row there is
    the 200 ``already_absent`` of the door, not the 404 of an unknown org."""
    from gateway.routes import operator as op

    a = _address("gone")

    async def _remove(slug: str):
        async with tenant_engine_scope(_dsn(world)):
            return await op.remove_organization_member(
                slug=slug, email=a, confirm=a, mode="remove", x_operator_token="t")

    monkeypatch.delenv("GATEWAY_OPERATOR_ORG_ALIASES", raising=False)
    with pytest.raises(HTTPException) as err:
        await _remove("dewin")
    assert err.value.status_code == 404
    monkeypatch.setenv("GATEWAY_OPERATOR_ORG_ALIASES", f"dewin={world.org_a}")
    assert await _remove("dewin") == {"already_absent": True, "email": a}


# ── The Aroh settings carry both halves to the box ──────────────────────────


def test_production_aliases_the_dewin_console_slug_to_its_tenant_org() -> None:
    conf = _read(GCP / "gcp.prod.conf")
    assert re.search(rf"(?m)^AROH_OPERATOR_ORG_ALIASES=dewin={DEWIN_TENANT}$", conf)
    # The same id that CRM and Knowledge already name as Dewin.
    assert re.search(rf"(?m)^AROH_CRM_ORGS={DEWIN_TENANT}$", conf)


def test_the_alias_travels_conf_to_metadata_to_render_to_app_env() -> None:
    infra = _read(GCP / "infra.sh")
    assert 'm="$m,aroh-operator-org-aliases=${AROH_OPERATOR_ORG_ALIASES:-none}"' in infra
    assert '"$AROH_OPERATOR_ORG_ALIASES"; do' in infra  # the no-comma check
    assert "which is not slug=orgid" in infra
    render = _read(GCP / "render_env.sh")
    assert 'operator_org_aliases="$(org_aliases aroh-operator-org-aliases)" || exit 1' in render
    assert '[OPERATOR_ORG_ALIASES]="$operator_org_aliases"' in render
    lib = _read(GCP / "lib.sh")
    assert "org_aliases() {" in lib
    tpl = _read(GCP / "env" / "app.env.template")
    assert re.search(r"(?m)^GATEWAY_OPERATOR_ORG_ALIASES=\{\{var:OPERATOR_ORG_ALIASES\}\}$", tpl)


def test_the_box_key_holds_seat_admin_for_the_app_seats_tab() -> None:
    """The app half: the Seats tab reads and writes through the Console
    ``seat_admin`` door with the box key. A key with no ``seat_admin`` gets a
    403, which the tab shows as the founder-only notice."""
    sh = _read(GCP / "cc_key.sh")
    base = re.search(r'(?m)^CC_KEY_BASE_CAPS="([a-z_,]+)"$', sh)
    assert base is not None
    caps = base.group(1).split(",")
    assert "seat_admin" in caps
    assert "provision" not in caps  # still only while sign-up is on
    from customer_console.deployment_keys import KNOWN_CAPABILITIES

    assert set(caps) <= KNOWN_CAPABILITIES
    from customer_console import auth

    assert auth.SEAT_ADMIN_CAPABILITY == "seat_admin"
