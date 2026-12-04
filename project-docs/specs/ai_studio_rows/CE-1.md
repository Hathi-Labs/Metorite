# CE-1

Tier: STD

Gate: AGENT-SAFE. Dark behind `STUDIO_ORGS`. Task 4791

## What

**Prebuilt first, as a check** (§6.6.2, D245.5). `studio_describe` gets the part `pieces` and a `need` argument. It searches the existing pieces for one need. It is a mode and not a new tool, because the core `studio` pack holds 10 tools (WS-67 TS-1b, `test_tool_packs_registry.py`). Today it searches the blocks and layouts, the catalog actions and the live tool packages. B4b, B4c, K1 and the core app slots join the search later.

`studio_plan` takes a `pieces` list beside the manifest. Each piece holds the need and the word `prebuilt` or `custom`. A prebuilt piece holds its id. A custom piece holds its kind and one gap sentence. The card shows the list in plain words.

The docstring of `studio_plan` tells Mira to find before she plans. The slice changes `studio_tools.py` only. It adds no tool and does not touch `tool_packs.py`.

## Done when

The plan card of a test build for "a spares app with a barcode scan screen" lists the prebuilt pieces with their ids. It also lists one custom screen with its gap. `studio_plan` refuses a custom piece with no gap sentence.

Fence: `tests/unit/test_studio_pieces.py`. Verify: `timeout 600 uv run pytest tests/unit/test_studio_pieces.py tests/unit/test_studio_builder_tools.py`, then `timeout 2400 uv run python scripts/affected_tests.py --run`.
