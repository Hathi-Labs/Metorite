# CE-3

Tier: HIGH

Gate: AGENT-SAFE. After G8 (the draft file store), G17 (revisions) and J7 (the code right). Dark: `tools:<org>` in `MAF_CODING_SCOPE` and `STUDIO_ORGS`. The run on production waits for SBX-9 and its gates (§6.6.7). Task 4792. Joins G7 (task 1192) and CA-14 (task 1042)

## What

**One engine builds a module into a Studio package** (§6.6.1, D245.1, D245.2, D245.8). `build_tool` gets a Studio form. It takes a target package, its draft hash (`based_on`) and a module name, beside the gap row of a chat build. `build_tool` stays the only caller of `start_build` (the SBX-F12 scan).

The session (`_build_session`) runs on `coding_harness_agent` in the `tools` container. It works in `pkg/`, with the five files of `PACKAGE_FILES`. It keeps the same package check and the same smoke command. It also gets read-only catalog tools (`studio_describe`, `studio_list_actions`).

After a good smoke run, the engine writes the checked copy under `modules/<name>/`. That copy becomes a new draft revision of the package (G8, G17). The org and the member come from `read_tool_binding` (R5). The gate is `sandbox_broker.tools_enabled(org)` (SBX-6a, task 4799). The slice never calls `maf_coding_scope_allows` for the `tools` target itself. gcp-sbx owns the sandbox path, so the slice sends a NOTE first.

## Done when

A test build with the fake model writes the five files of a module under `modules/<name>/` into the draft of a package. A failed smoke run writes nothing. A stale `based_on` writes nothing. The engine refuses a package of another member or org (R5). No member code runs on the box.

Fence: `tests/unit/test_user_tool_build_studio.py`. A live model check runs on metorite-home.
