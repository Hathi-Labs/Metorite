# R3-C

Tier: HIGH

Gate: OWNER-GATE (the flip)

## What

BUILT on `stu-local-sdk`, dark behind `STUDIO_SCREEN_AI_ORGS` and `STUDIO_SCREEN_SDK_ORGS` (task 5549). The flip is OWNER-GATE

## Done when

`cc.ai.complete({prompt, data, max_tokens})` runs one model call as the viewer, through `POST /studio/apps/{id}/screen/ai` (`screen_ai.py`). The frame cannot name a model or a tier: a body key `tier` or `model` gets 422. The server always uses `tier-fast`, because a Studio manifest has no `scopes`. `max_tokens` is at most 2000. The cap is 200,000 tokens per viewer, per app and per month. A viewer at the cap gets 429 `ai_budget_exhausted` before a model call. Before the call, one committed transaction takes an advisory lock on the org, the app and the viewer. It sums the `app_audit` rows of kind `ai` of this month, and then it writes a reserved row with the estimate. The estimate is the UTF-8 bytes of the messages, plus `max_tokens`. A byte-level tokenizer makes at most one token for each byte, so the estimate is an upper bound, and one viewer can pass the cap by one call at most. After the call, the route sets that row to the real tokens (`ran`). A 400, 402 or 403 of the Console sets 0 tokens (`refused`). A timeout, a 5xx or a cancel keeps the estimate (`unknown`), because the Console bills the call. So a parallel call counts the earlier ones. The run context holds the session member with `member_verified`. The prompt and the data reach the model in the frame of `acb_skills.untrusted`, and the call has no tools. The answer goes back to the frame as plain text. The row holds the tokens, the cost and the model, with `surface: screen`, and no text. A 402 of the Console reaches the screen as `door_refused` with the credits sentence. A 400 or a 403 of the Console (the per-run breaker) is 403 `ai_refused`, with a sentence that asks for no retry. A call needs a click (choice 3). An install viewer gets `read_only` (choice 4). R8: `test_studio_screen_ai_r8.py`: the cap counts only the rows of this org and this viewer, the row commits before the call, and 6 calls at once at the cap minus 1 token reach the router once. Fences: `test_studio_screen_ai.py`, `test_studio_route_gate.py`, `test_flag_reload.py`, `test_chat_parity.py`, `ccBridge.test.ts`, `realDoor.test.ts`, `mockDoor.test.ts`, `gateway.test.ts`
