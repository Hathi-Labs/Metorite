"""WS-STU STU-ART (task 6523) — the picture work of the graphics of an app.

Pure: no database and no network. The routes and the store are in
``test_studio_assets_r8.py``. Spec: ``ai_studio.md`` §14 Group ART.
"""

from __future__ import annotations

import io

import pytest

pytest.importorskip("PIL")

from acb_common.studio_manifest import manifest_hash, validate_manifest
from gateway.studio import art
from PIL import Image

BASE = {"studio": 1, "id": "kiosk", "name": "Kiosk", "purpose": "Log visits."}


def _png(color: tuple[int, int, int], size: int = 1024) -> bytes:
    out = io.BytesIO()
    Image.new("RGB", (size, size), color).save(out, format="PNG")
    return out.getvalue()


@pytest.mark.parametrize("kind", sorted(art.KINDS))
def test_each_kind_is_a_webp_of_its_size_and_nothing_is_scaled_up(kind: str) -> None:
    made = art.make_asset(_png((200, 40, 40)), kind)
    image = Image.open(io.BytesIO(made.data))
    assert image.format == "WEBP" and image.size == art.KINDS[kind] == (made.width, made.height)
    assert made.width <= 1024 and made.height <= 1024
    assert len(made.data) <= art.MAX_ASSET_BYTES and len(made.stamp) == 64


def test_a_file_that_is_no_image_and_a_bad_kind_are_refused() -> None:
    with pytest.raises(art.AssetRefused):
        art.make_asset(b"<svg/>", "icon")
    with pytest.raises(art.AssetRefused):
        art.make_asset(_png((1, 2, 3)), "poster")


def test_the_palette_names_the_logo_colour_and_the_prompt_carries_it() -> None:
    colours = art.palette(_png((200, 40, 40), 256))
    assert colours == ["#c82828"]
    prompt = art.art_prompt("Kiosk", "Log visits.", "icon", "urgent_stage", "", colours)
    assert "#c82828" in prompt and "urgent stage" in prompt and "No text" in prompt
    assert art.palette(_png((255, 255, 255), 64)) == [] and art.palette(b"junk") == []


def test_the_manifest_key_holds_names_and_stamps_and_the_hash_leaves_it_out() -> None:
    with_art = {**BASE, "assets": {"urgent": {"stamp": "a" * 64, "kind": "icon"}}}
    assert validate_manifest(with_art) == []
    assert manifest_hash(with_art) == manifest_hash(BASE)
    for bad in ({"Urgent": {"stamp": "a" * 64, "kind": "icon"}},
                {"x": {"stamp": "https://a.example/x.png", "kind": "icon"}},
                {"x": {"stamp": "a" * 64, "kind": "poster"}},
                {f"n{i}": {"stamp": "a" * 64, "kind": "icon"} for i in range(41)}):
        assert validate_manifest({**BASE, "assets": bad}) != [], bad
