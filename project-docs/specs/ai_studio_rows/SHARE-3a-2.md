# SHARE-3a-2

Tier: HIGH

Gate: AGENT-SAFE. After PR 5091. Verified against code on 2026-12-25

## What

**The control (task 6700).** The audit split this row in two. Build from the parts.

- [SHARE-3a-2a](SHARE-3a-2a.md) (task 6861): people, in the window "Who can use this app".
- [SHARE-3a-2b](SHARE-3a-2b.md) (task 6862): teams and Everyone.
- [SHARE-3a-2e](SHARE-3a-2e.md) (task 7211): two sentences of the cards that were not always true.

Both parts use one flag, `NEXT_PUBLIC_STUDIO_SHARE`, default off. It is a build switch of the web app. The flip is the owner's act, after 2b.

**Decided on 2026-12-25.**

- This row changes nothing for an admin who does not own the app. SHARE-3a-4 holds that question.
- A share needs `studio:publish`, as D180.3 says.
- The window has two tabs: "Who can open it" and "What they can do".
- The window gives no count of the people who lose a role, because no route gives that count.
- SHARE-3a-5 (task 6863) is the chat twin of the removal of an install. It goes with 2b.

Out: a new route, a server change, a migration, the transfer, and the chat.

## Done when

SHARE-3a-2a and SHARE-3a-2b are on main, and the owner approves the captures on task 6530
