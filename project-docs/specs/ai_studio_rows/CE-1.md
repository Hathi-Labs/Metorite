# CE-1

Tier: STD

Gate: AGENT-SAFE. Dark behind `STUDIO_ORGS`. Task 4791

## What

**Prebuilt first, as a check** (§6.6.2, D245). A new builder tool, `studio_find_piece`, searches the blocks, layouts, catalog actions, first-party logic modules, live tool packages, templates and core app slots for one need. `studio_plan` takes a `pieces` list beside the manifest: the need, `prebuilt` or `custom`, the id of a prebuilt piece, or the kind and one gap sentence of a custom piece. The card shows the list in plain words. The search covers what exists today: blocks and layouts, catalog actions and live tool packages. B4b, B4c, K1 and the slots join later The `studio` pack rules tell Mira to find before she plans. The slice touches `studio_tools.py` and `tool_packs.py`, so it sends a NOTE to gcp-stl and gcp-rsa first

## Done when

The plan card of a test build for "a spares app with a barcode scan screen" lists the prebuilt pieces with their ids and one custom screen with its gap. `studio_plan` refuses a custom piece with no gap sentence. Fence: `tests/unit/test_studio_find_piece.py`. Verify: `timeout 600 uv run pytest tests/unit/test_studio_find_piece.py tests/unit/test_studio_builder_tools.py`, then `timeout 2400 uv run python scripts/affected_tests.py --run`
