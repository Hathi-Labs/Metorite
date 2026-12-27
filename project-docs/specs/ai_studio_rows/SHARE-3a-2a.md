# SHARE-3a-2a

Tier: HIGH

Gate: AGENT-SAFE. After PR 5091. It merges dark (D218). Rung 2 (demo task 2893). Verified against code on 2026-12-25

## What

🔨 **BUILT, dark behind `NEXT_PUBLIC_STUDIO_SHARE` (2026-12-26, task 6861). The owner approved the preview on 2026-12-27.**

**Share with people (task 6861).** An owner shares an app with a person, and takes the share back, in the window "Who can use this app". The flag is `NEXT_PUBLIC_STUDIO_SHARE`, default off.

Files, in `workbench/control_plane/src`:

- `components/studio/AppAccessDialog.tsx`: the window and its two tabs.
- `components/studio/AppShare.tsx`: the first tab. It only draws. `components/studio/AccessRow.tsx` is the one row for a name in both tabs.
- `lib/studio/appShare.ts`: the calls and the flow. `lib/studio/appShareModel.ts`: the words.
- `lib/studio/appAccess.ts` and `appAccessModel.ts`: the audience, the roles, and the words that change with the flag.
- `lib/studio/shareFlag.ts`: the flag. Also `chat_parity.py`.

Out: teams and Everyone (SHARE-3a-2b), a new route, a server change, the transfer and the chat.

**The window.**

- With the flag on, the button shows for the owner, also when the roles are off.
- With the roles on, the window has two tabs: "Who can open it" and "What they can do". With the roles off, it shows the first part only.
- With the flag off, the window is as before.
- The first tab shows the words of the audience for the page. It shows a team and Everyone as facts, with no control.
- The next page comes from `next_after`, sent as `?after=`. After a 422 on `after`, the tab starts again at the first page.
- "Remove" shows only when `shared_by_you` is true. A person with no name shows by the address.
- The window cannot remove the share of an account that is not active. The chat can.
- A private copy has a count and no "Remove".

**Share.**

- The owner picks a person. The window calls `share/check` with that address, and shows a card.
- The card says the name, the address, AI Studio, guest, how the person has the app, and what changes.
- For a person with no AI Studio, each right and each way of the card names AI Studio as the condition.
- When Keep or Restore gives no answer and no read works, the window says that it does not know the result.
- With the roles on, the card says the roles, and if the person may save or delete. With the roles off, it says no word about roles.
- For a paused app, the card says that this is not known.
- The card says that later versions come at once. It says that a later version with code needs approval.
- The card says that no message goes out, and that the person does not see the sample rows.
- "Share" sends `version` and `share_hash`.
- After a 409, the window checks again and shows a new card. It never sends the old body again.
- After a lost answer, the window checks again and says what stands. It sends nothing on its own.

**Remove.**

- The window calls `share/check` with `act: unshare`. The card says what the person keeps and which roles go.
- The window checks again before the delete and compares the hash. A difference gives a new card.
- The path holds the `user_id`, and never the address.

**Refusals.**

- Not kept: offer "Keep". Archived: offer "Restore".
- The end date, the archive and the pause belong to the own copy of the owner. When somebody has the app in another way, the words say "your own copy", and never "this app".
- After a failed "Keep" or "Restore", the window reads again and says what stands. A read that fails is "not known", and offers "Try again".
- Not published: "Publish the app first. Then you can share it."
- A code app with no approval: offer "Ask for approval".
- No right: "You cannot share this app or give roles. Ask an admin of your company for the right to publish apps." The window reads the right from the capabilities of the session. A 403 of the server gives the same words.

After each act, the window reads the audience and each roles section again. So an old `map_hash` gives no false error. The role field says "Give this role to a person or a team" and "A role does not share the app."

**Also repaired here, for a member of a shared app.** These are four texts of the reviews of SHARE-1i. They show only when the server sends `can`, so they are behind `STUDIO_APP_ROLES_ORGS`.

- When only some objects need an update, the bar names both ways: an update and a role.
- A label that is plural already stays, so "Customers" does not become "Customerses".
  "Lens", "Gas", "Canvas", "Alias" and "GPS" still take their ending.
- After a lost answer, the words are true for an addition and for a removal.
- A form that cannot be saved says its reason one time, under the field.

**Parity.** The share, the check and the unshare are covered by `studio_app_people`. The approval ask is covered by `studio_request_approval`. Each route is in `OWNER_ROUTES` of `viewerSurfaces.test.ts`.

Verify: `npx tsc --noEmit && npx vitest run` in `workbench/control_plane`. Then `uv run pytest tests/unit/test_chat_parity.py tests/unit/test_studio_package_audience_r8.py tests/unit/test_studio_package_share_routes_r8.py tests/unit/test_studio_share_check_r8.py tests/unit/test_studio_route_gate.py -q` on a database.

## Done when

A vitest proves each case here: a share, a removal, and each 409. It proves a person with `shared_by_you` false, and the page 422. It proves not kept, a code app, no right, paused, roles off and flag off. A share with the flag on opens the app for the second member on the local stack. The PR body holds the captures
