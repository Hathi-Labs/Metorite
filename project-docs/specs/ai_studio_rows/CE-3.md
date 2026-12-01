# CE-3

Tier: HIGH

Gate: AGENT-SAFE. Dark: `tools:<org>` in `MAF_CODING_SCOPE` and `STUDIO_ORGS`. The run on production waits for the sandbox switch-ons (SBX-G10, G11, G13, BH-3, SBX-9). Task 4792. Joins G7 (task 1192) and CA-14 (task 1042)

## What

**One engine builds a module into a Studio package** (§6.6.1, D245.1, D245.2). `user_tool_build.start_build` takes a target package, its draft hash (`based_on`) and a module name, beside the gap row of a chat build. The session runs on `coding_harness_agent` in the `tools` container. It gets read-only catalog tools (`studio_describe`, `studio_list_actions`). The checked files land as a new draft revision of that package through `packages_store`. gcp-sbx owns the sandbox path, so the slice sends a NOTE first

## Done when

A test build with the fake model writes `modules/<name>.py` and its smoke test into the draft of a package. A stale `based_on` writes nothing. The engine refuses a package of another member or org (R5). No member code runs on the box. Fence: `tests/unit/test_user_tool_build_studio.py`. A live model check runs on metorite-home
