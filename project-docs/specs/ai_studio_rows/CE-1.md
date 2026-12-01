# CE-1

Tier: STD

Gate: AGENT-SAFE. Dark behind `STUDIO_ORGS`. Task 4791

## What

**Prebuilt first, as a check** (§6.6.2, D245). A new builder tool, `studio_find_piece`, searches the blocks, layouts, catalog actions, first-party logic modules, live tool packages, templates and core app slots for one need. The plan card (`studio_plan`) lists each piece: a prebuilt piece with its id, or a custom piece with its kind and one sentence of its gap. The `studio` pack rules tell Mira to find before she plans. The slice touches `studio_tools.py` and `tool_packs.py`, so it sends a NOTE to gcp-stl and gcp-rsa first

## Done when

The plan card of a test build for "a spares app with a barcode scan screen" lists the prebuilt pieces with their ids and one custom screen with its gap. The validator refuses a custom piece with no gap sentence. It refuses a custom piece whose need `studio_find_piece` answered with a prebuilt piece, unless the member chose custom. Fence: `tests/unit/test_studio_find_piece.py`
