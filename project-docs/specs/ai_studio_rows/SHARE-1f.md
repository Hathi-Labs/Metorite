# SHARE-1f

Tier: HIGH

Gate: AGENT-SAFE. After SHARE-1a. The UI gate of D145 comes with SHARE-1g

## What

🔨 **SHARE-1f-1 BUILT, dark behind `STUDIO_APP_ROLES_ORGS` (2026-12-23, PR 4905): the server half.** The package read gains `can`, and the upload opens.

🔨 **SHARE-1f-2 BUILT, dark behind `STUDIO_APP_ROLES_ORGS` (2026-12-24, PR 5001): the screens.** Each block that writes asks `mayWrite` of `src/lib/studio/memberCan.ts`. With no `can`, each screen behaves as before.

- `can` is `{"<object>": {"verbs": [...], "closed": [...], "unread": [...], "no_new": [...]}}`. `closed` names each key that no write of the member sets.
- `unread` names each key that some record hides from the member in the app (`objects_store.unread_keys`). A member who reads no record gets each key.
- `closed` also names a lines field when the member writes no line of it.
- `closed` of a line object holds its closed keys also with no write verb, because the member writes it with the parent.
- `no_new` names each lines field that takes no new line. The sheet then has no "Add row", and it refuses a paste that makes a line.
- `inside` (SHARE-1c-3b) is on a line object that the member writes with a save of the parent: `{"object": "<parent>", "verbs": ["create", "update"]}`. Each other object does not have the key.
- `readableDetail` marks each closed field. So a cell, a paste, a drag and a form leave it out.
- An object that only a logic module writes keeps its read verbs.
- `create` goes when a save can never work, such as a required field that is closed.
- A member who does not own the app stores at most 10 percent of the file limit of the org.

**Also in SHARE-1f-2.** An empty field reads as empty for a member who may read it, and as "Hidden" for one who may not. This holds for a field with a level and for a field with none.

A field that was closed or hidden when a form opened stays so until the form opens again. An edit form of a member sends only the keys that the member touched. A new record goes out as the one of the owner, less the closed keys.

The page of a code screen notes each key that was hidden since the document of the frame loaded (`hiddenMemory.ts`). A role that only reads counts too. An update that names a noted key stops until the frame loads again. This holds for each value but `undefined`, and also when the key is readable or closed now. It reads a bare row and the lines of a save too. The door decides each other key.

The rights of the page can be older than the ones of the door. So a line under a closed lines key stops in the page. The door takes no such line, also with no change. The page also stops each key of an object that `can` does not name.

The refusal stays until the page loads again, also when the screen read the record again. This is the accepted safe side. A create has no stored value to lose, so only a closed key with a value stops there.

⚠️ A limit: a role that shrinks and grows between two package reads is not noted.

A code screen of such a member opens no approval card, because the server refuses each one. So the answer of `changesLeft` counts no card. A save whose click ended says "Press Save again". A second save of one press says that the first one was saved. A delete from a code screen says to use the page of the record, or to ask the owner.

**A member who does not read an object (SHARE-1g-2, 2026-12-25).** No screen tells this member that the object is empty. `hidesRecords` of `memberCan.ts` asks `mayRead`, the same question as the rail.

- With no page in the address, the app opens on the first page that the rail shows to this member. This holds with a menu and with none (`landingPage`). The owner and the flag off keep the rule of task 6781.
- A member who reads nothing gets one sentence: "You cannot see the records of this app yet. Ask its owner for a role." The bar says no other sentence. In an app that uses CRM or project data, or what another app exports, a page with a code screen still draws. That data needs no role of this app.
- **A member whom `core` closes (task 7406, 2027-01-01).** The bar says: "You can read this app, but you cannot change its records, because it reads, or has read, records from outside the app." It speaks of this member only, because another member can have the right (`viewer.core_app`). With the roles off, the sentence "You can read this app. Only its owner can change it." stays.
- Each block of such an object says: "You cannot see these records. Ask the owner of the app for a role." It makes no read. So it draws no filter, no count and no "yet". This holds for a table, a board, a chart, a stat, a detail, a calendar, a tree and a PDF block. It holds also for a related table and a sheet of lines.
- The activity of a record leaves out the comments that the member does not read.
- **A link that the member cannot pick (SHARE-1i, task 6851).** No form asks a member for the id of a record. A stored link shows as text, or as "Restricted" or "Hidden". With no link, the field says "You cannot see Customers, so you cannot pick one here." It then says whom to ask for what.
- A required link that the member cannot pick stops the form. The form says so at the top, and the save button is off.
- **An app that needs an update.** `can` holds `changed` for each object. `read` means that a newer publish changed its access, so the door answers `app_changed` for each act. `write` means the same for the writes that the role has, because the access of a roll-up parent changed. Null means none. Each sentence above is then the one of the door: "The access rules of this app changed after it was installed. Ask the owner of the app to update it, then try again."
- An older gateway sends no `changed`. The screen then says "You cannot see these records now. Ask the owner of the app." This is true for both reasons.
- The words ask for an update only when an update helps. An object that did not change asks for a role, also when another object changed. When some objects need a role and some an update, the one sentence of the app names both.
- `write` also marks an object of lines with no write action of its own, when a save of its parent would write it.
- ⚠️ A limit: a row rule can show no record to a member who reads the object. The table then says "No jobs yet", as for an empty table. `can` names no row rule, and the read answers only the count of the rows that the member sees. So the screen cannot tell the two apart.
- ⚠️ A limit: a code screen draws its own words for an empty list.

**What a code screen answers for a key of a write:**

- An update that names a key which the member does not read now gets a refusal that names the field.
- An update that names a key which was hidden before in the same screen, and is readable now, gets other words. They ask for a page load, and they name no field. An update of an object that `can` does not name gets the same words.
- An update that names a closed key which the member always read goes to the door. The door takes an unchanged value. It refuses a changed one with words that name the field. A closed lines field is the exception. When it holds a line, the save stops in the screen, also with no change.
- A create that names a closed key with a value gets a refusal that names the field. A blank value, `null` or an empty text, goes to the door.

**The owner reads these points before the flag goes on.**

- ⚠️ With click writes on (`STUDIO_SCREEN_CLICK_WRITES_ORGS`), the code of an app writes as the member after one click. It stays within the role of the member. The member sees no approval card, and the code chooses the record and the values. A generated screen gets no other new right.
- ⚠️ A role that hides a lines field now stops a save of these lines. The door answers 422 `field_invalid`, as for each other hidden key. Before, it saved them.
- ⚠️ Each gateway must send `unread` before the flag goes on. An older one gives a role that only reads no closed key, so the page has nothing to note.
- ⚠️ Task 6780 (SHARE-1h, the hidden long text) must be on production before the flag goes on.
- ⚠️ Set one usable `STUDIO_DIRECT_KEY` on the gateway and the workbench of each box before `STUDIO_FIELD_SENSITIVITY_ORGS` goes on. A read with no direct proof leaves a `personal` key of an open object out. `can.unread` does not name that key, because it speaks of the app surface. The answer does not mark it either, so an empty value and a hidden one look the same. A later save with the proof can then erase the stored value.
- A table can say "Hidden" for an empty field that is not hidden on that record, because `unread` speaks of some record. This is the accepted safe side. No screen says "empty" for a value that exists.
- `unread` names too much when two grants with one `where` hide different keys. The door shows a key that one of the two shows. The screen then says "Hidden" for an empty value.
- A line whose parent the member only reads still shows New, Edit and Delete. Each one fails with the words of the server.
- `can` can promise a create that always fails. Two roles read the object with one `where`, one of them writes and hides a key, and the other hides nothing. This holds for a new line too (`no_new`). The door refuses it with words, and nothing leaks.

**The app draws what the member may do (task 6600, from SHARE-1b).** `_viewer_out` (`routes/studio/packages.py`) gives `can`. It is an answer only. No route takes it, and no table stores it, so D12 holds.

- The server computes it from `viewer.row_viewer`, `viewer.may_write` and the verbs that the manifest declares.
- It holds the reads too. `railModel.objectReadable` hides each object with `access` from every viewer today.
- It names each key that every write grant of the member hides, so a form leaves that key out.
- With the flag off, the answer has no `can`, and the renderer behaves as today.

**The renderer.** `can` replaces `ctx.owner` for create, update and delete. Render and logic stay for the owner. The files are `realDoor.ts`, `packagePreview.ts`, `viewBlocks.ts`, `rowAction.ts`, `bulkAction.ts`, `recordPageModel.ts` and `railModel.ts` in `src/lib/studio/`. The others are `StudioRecord.tsx`, and `AppFrame.tsx` and `page.tsx` of `app/studio/package-preview/`.

**The help text (open).** It waits for SHARE-1e (PR 4850), because the text is false before that change. `TriggerPanel.tsx` says that the record arrives as `{{trigger.*}}`. It must also say what a member who does not own the app gets: no record id, no writer and no changed keys (SHARE-1e).

**The upload (built in 1f-1).** With the flag on, `routes/studio/files.py` opens for a member with the write role. It checks the installed field, the write grant and the closed keys. A member can open a file that they attached.

**Not here:** the dialog (SHARE-1g) and the chat (SHARE-1c). A generated screen gets no new right, because the door decides.

Verify: `uv run pytest tests/unit/test_studio_package_viewer_r8.py tests/unit/test_studio_file_upload_r8.py tests/unit/test_studio_package_routes.py -q` on a database, and `npx tsc --noEmit && npx vitest run` in `workbench/control_plane`.

## Done when

R8: `can` equals what the door allows, for each verb and each role. A writer uploads a file. A reader, a hidden key and a field of a newer version are refused. A vitest covers `can` for each block that writes, and one goes red when a block reads `ctx.owner` again. A member with no role sees the read-only sentence and no write control
