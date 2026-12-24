# SHARE-3c

Tier: HIGH

Gate: **not ready to build.** The open points below come first. After SHARE-1e (PR 4850) and SHARE-3a-2, and last in this group. UI gate, D145 preview on task 6530

## What

**A new owner of an app (task 6704).** The audit of 2026-12-23 refused the old text, because it did not say what moves. This text replaces it. The act gives private records to another person, so each default is the strict one.

**The act.** The owner offers the app to one active member. The new owner accepts, and only then does one transaction move it. An owner who left cannot offer, so an admin with `admin:members:manage` acts for them. An admin never takes an app from an active owner.

**It refuses** an agent on either side, a person of another org, a suspended member and an unknown address, with one text. It refuses a new owner with no `feature:studio`. When the app has an org install, a team install or a share, it also refuses one with no `studio:publish`. It refuses a code app for a person with no code right. It refuses a person who rejected the live version, because an owner can approve their own version. It refuses a clash of the manifest id.

| Thing | Rule |
|---|---|
| `apps.owner_email` | moves |
| Records and files | the new owner reads each one, also with a row rule. The card says so, with the count |
| The draft | moves after a separate yes. The draft history from before the act does not show |
| The private install | moves. A second private install of the new owner goes first |
| Shares | `granted_by` and `installed_by` move together, so each person keeps the app |
| Role maps | stay. The address of the old owner goes out |
| Run-as consent of the old owner | ends only when they lose the install |
| Org accounts and approvals | ask for a new approval |
| Connections and tokens of a member | never move |
| Workflows, webhook secrets and run history of the old owner | never move. The card lists them |
| Build chats, private views and staged uploads | never move |
| Open and approved asks of the old owner | end in the same transaction, through one new store function |

**Order of the locks.** The `apps` row `FOR UPDATE`, then the org lock, then the status and the rights of the new owner. That is the order of a publish.

**Parts.** 3c-1 is the server act. 3c-2 is the offer, the accept and the screen. 3c-3 is the admin act for an owner who left. The flag is `STUDIO_APP_TRANSFER_ORGS`, default empty. The chat gets a parity row "human act".

**Open points, from the second audit (2026-12-23).** Write each answer into this row before the build.

1. The offer needs a table, an expiry, a withdraw and a limit. A consent hash decides what the accept does when the app changed after the offer.
2. The draft history needs a mark or a delete, because `list_revisions`, `get_revision` and `revert_to_revision` filter on the owner only. Say what happens with no yes for the draft.
3. The clash check needs `lock_create`, before the org lock. A publish of a template takes them in that order.
4. A chat render (BRAIN-3) locks an ask row and then waits on `apps`. So name the place of the ask rows in the order.
5. Two org locks exist. This act takes `package_install:<org>`.
6. The reject guard reads the highest version that another person rejected. Refuse a new owner whose reject still holds it. After the act, an approval by the old owner (`source: self`) counts for nothing.
7. Refuse while a delete of the app runs, because it takes many transactions.
8. The address of the new owner goes out of each role map and each share too.
9. The private install can meet `ClaimTaken`. Name the answer.
10. No helper reads `studio:publish` of another member inside an open transaction. `holds_studio` reads only `feature:studio`.

**Two questions for the owner.** Does the app stop for everyone until an admin approves its org account again? The default is no: the approved version runs on, and only the pins of the org account end. May the new owner read `restricted` fields? The default is yes, and the card says so.

Verify: `uv run pytest tests/unit/test_studio_app_transfer_r8.py tests/unit/test_studio_package_install_r8.py tests/unit/test_studio_package_share_routes_r8.py tests/unit/test_studio_run_as_access_r8.py tests/unit/test_app_requests_r8.py tests/unit/test_studio_route_gate.py tests/unit/test_chat_parity.py -q` on a database. The build makes the first file.

## Done when

R8, two orgs, with one case for each line of the table and for each refusal. After the act, the old owner has the rights of a viewer, or gets 404. A failed audit row rolls everything back. A transfer beside a publish, a purge or a spend ends with one owner and no deadlock. The audit row names both people, and no log line holds an address
