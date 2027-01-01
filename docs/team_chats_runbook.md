# Team chats: the runbook for support

This runbook tells support and the owner what to do about Team chats in production. The spec is `project-docs/specs/team_chats.md`. The state of each case is in `project-docs/research/whatsapp_groups_2026-12/live_readiness.md`.

## 1. What Team chats is

An admin exports a WhatsApp group on a phone and adds the file on the Team chats page. The company keeps the messages, and a named person reads them, in the page or through Mira in the chat. The messages go after the period that the admin chose.

## 2. Remove a group on request

Support cannot remove a group for a company. The admin of the company does it. Support tells the admin these steps.

1. Open **Team chats** and open the group.
2. Open the menu **Change this group**.
3. Choose **Remove group**.
4. Read the words "Remove this group?" and choose **Remove group** again.

The remove erases the messages, the records of each file, the list of readers and the items of What happened. The channel row stays, with its state set to archived. The remove cannot be undone.

An admin who does not read the group can still remove it. `DELETE /team-chats/{id}` needs only the right `admin:access:manage` (`routes/team_chats/changes.py`, `core.require_manage`). The admin sees the group in the list for that reason.

## 3. Remove one person's messages

Use this section when a person in a group asks for their messages to go. That person is often not a Metorite user. Task 6163 built the action. The page has no button for it yet, so the admin sends two calls from a signed-in browser.

1. The admin names themselves a reader of the group, if they are not one. The action needs a reader and the right `admin:access:manage`.
2. The admin sends `POST /api/team-chats/{id}/senders` with no body. The answer lists each person of the group, with `sender` and `address`.
3. The admin copies the row of the person. Then the admin sends `POST /api/team-chats/{id}/forget-sender` with `{"sender": ..., "address": ...}` from that row. Send both fields. A name that is not in the group removes nothing.
4. The answer is `{"removed": n}`. Write `n` in the reply to the person.

The messages of the person go. The items of What happened that came from them, or that name them, go too. A later file keeps their messages out. The audit row `org.team_chat_sender_removed` holds the count only.

If the admin removes the whole group and adds it again, the list of removed people is gone. Do steps 2 and 3 again after the new import.

## 4. Turn Team chats off for one company

`TEAM_CHATS_ORGS` is `*` on production since 2026-12-11. The reader is `team_channels/flags.team_chats_allowed`. It reads a comma list of org ids, and `*` opens every org. A second list, `TEAM_CHATS_OFF_ORGS`, closes one org, and it wins (task 6174). Do not change `TEAM_CHATS_ORGS` for one company.

**First, when the company has a linked number.** Ask its admin to open Team chats and press Disconnect. Ask the admin to finish each request to remove a group or a person (§2 and §3) too. When the company is on the list, each of these pages answers 404. Then only the phone itself can end the link. Until then, the service still receives the messages of the number, and it drops them.

1. Run `bash scripts/flag_flip.sh TEAM_CHATS_OFF_ORGS --add <org id> --task <n>`. Add `--dry-run` first to see the change. This closes, so it needs no owner answer.
2. To give Team chats back, run the same command with `--remove <org id> --owner-approved <answer id>`. That is an owner act, because it opens the history again.

The flag reloads with no restart (`docs/flag_reload.md`).

**Connect WhatsApp stops too.** The door answers a signed 404, and the service drops each new message of that company. Those messages do not come back, and the page shows no hole for them. An edit and a delete are lost too. So a message that its sender deleted in that time shows again when you give Team chats back.

Tell the company first. To keep the messages, do not use this list.

**Aroh.** The two steps above are for Metorite. `aroh-prod-1` has no shell, and `deploy/gcp/render_env.sh` writes `.env` again at each boot and each release, from the metadata of the VM. So the list lives in the conf file. The company stays open until the end of step 3, and no faster way exists:

1. Add the org id to `AROH_TEAM_CHATS_OFF_ORGS` in `deploy/gcp/gcp.prod.conf`, with `;` between two ids, and merge it.
2. From a checkout of that merge, run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh configure <live SHA>`. Give the full SHA that the VM runs now. This writes the metadata only. An old checkout writes the old list. With no SHA, the next boot deploys the head of `main`. With no `AROH_CONF`, the command changes the test stack.
3. Run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh release <SHA of the merge>` (`deploy/gcp/RELEASE.md` §9.2). The company closes at the switch. A release of the live SHA does nothing. The release also ships each other commit up to that SHA, with its migrations.
4. Run `AROH_CONF=gcp.prod.conf bash deploy/gcp/infra.sh flags`. The line `TEAM_CHATS_OFF_ORGS` must say `n=` and the number of ids.

⚠️ **A rollback opens the company again** when the release before it had the old list. A rollback does no render. After one, do step 4. When the count is wrong, release a new SHA that holds the list.

To give Team chats back on Aroh, get the yes of the owner first. Then take the id out of the conf file, merge it, and do steps 2 to 4. With no id left, the line says `off`.

What the company sees when the flag is off:

- Each route under `/team-chats` answers 404 with the code `not_found`.
- The page says "Team chats is not on for your company yet."
- The packs `team-chats`, `whatsapp-groups` and `whatsapp-answers` hide themselves for the org (`tool_packs.hidden_packs`). Mira has no tool to read a group, and a run of that org no longer reads a team chat.
- The job that finds What happened stops with the reason `off`.

The data stays, and the hourly delete keeps running. The org gets its history back when you take it off the list.

## 5. Roll back the flag for everybody

This is an owner act. It needs a dated `enforcement-flip` grant in `.claude/OWNER_GRANTS.md`. Run it on the box as `acb`.

1. Run `bash scripts/flag_flip.sh TEAM_CHATS_ORGS --off --task <n>`. Add `--dry-run` first to see the change.
2. The tool writes one backup for each env file, named `.env.bak.<stamp>.flagflip-<n>`. It keeps the file inode.
3. The gateway reloads on SIGHUP. The tool waits for the line `flags.reloaded`. No restart happens.

The data stays. The hourly delete keeps running, because `routes/team_chats/sweep.py` reads no flag. Each group keeps its promise of the period.

To remove the pack `team-chats` from `TOOL_PACKS` too, edit that value and restart the gateway. `TOOL_PACKS` is not a `*_ORGS` flag, so it does not reload. The flag already hides the pack, so you rarely need this step.

## 6. The log lines

All lines are in the gateway log. No line holds a title, a file name, a name, an email, a phone number or a message. The fence is `test_no_log_line_holds_a_text_a_name_a_phone_or_a_title`.

On the box, run `sudo journalctl -u acb-gateway --since "1 hour ago" -o cat | grep team_chats.`

| Event | Level | Meaning |
|---|---|---|
| `team_chats.ingested` | info | The store took one file. Fields: `channel_id`, `import_id`, `source`, `read`, `added`, `skipped`, `too_old`. |
| `team_chats.ingest_failed` | warning | The store failed in the transaction. Nothing was saved. The admin sees `import_failed`. |
| `team_chats.import_done` | info | One import finished. Fields: `kind` (`new` or `later`), `organization_id`, `channel_id`, `read`, `added`, `skipped`, `too_old`, `duration_ms`. |
| `team_chats.import_refused` | info for 4xx, warning for 5xx | One import did not succeed. Fields: `code`, `status`, `kind`, `organization_id`, `channel_id` (when known). |
| `team_chats.swept` | info | The hourly delete removed `rows` old messages. |
| `team_chats.sweep_org_failed` | warning | The delete failed for one org. The others go on. Fields: `organization_id`, `error_type`. |
| `team_chats.sweep_failed` | warning | A whole pass failed. The loop tries again in one hour. |
| `team_chats.sweep_started` | info | The loop started with the gateway. |
| `team_chats.insights_batch` | info | The job read one batch of messages and saved the items. |
| `team_chats.insights_end` | info | The job ended. Field `reason`: `read` (all read), `more` (a second run follows), `nothing_new`, `off` (the flag or the Router is off), `no_group`, `daily_cap` (the credit cap of the day), `no_answer` (the model gave none), `bad_answer`, `stale` (a newer run or a remove came first). |
| `team_chats.insights_refused` | warning | The Router refused the call. Field `router_status`. |
| `team_chats.insights_no_answer` | warning | The call failed, with the error class. |
| `team_chats.insights_failed` | warning | The job raised an error, and the queue tries it again. |
| `team_chats.insights_not_queued` | warning | The import saved the messages, but the job did not reach the queue. |

What to tell the admin for each `code` of `team_chats.import_refused`. These words come from `workbench/control_plane/src/app/team-chats/lib/words.ts`. The page shows the same words.

| Code | Status | Tell the admin |
|---|---|---|
| `too_large` | 413 | "This file is too big. Export the chat again, and choose Without media." |
| `too_many_messages` | 413 | "This group has too many messages. We can take 100,000 at most." |
| `no_messages` | 422 | "There are no WhatsApp messages in this file. Export the chat again, and choose the new file." |
| `no_file`, `bad_form` | 422, 400 | Choose the file from the phone first. Try again. |
| `date_order_unknown` | 409 | "We need to know how this phone writes a date." The admin picks the order in the dialog. |
| `bad_timezone`, `bad_date_order` | 422 | Change the time zone or the date, and try again. |
| `busy` | 409 | "Someone in your company is changing Team chats right now. Try again in a minute." Only one import runs for each org. |
| `title_taken` | 409 | "You already have a group with this name. Give this one another name." |
| `db_busy` | 503 | "We are busy with another file. Try again in a minute." Two imports run on the server already, or the database is slow. |
| `import_timeout` | 503 | "This took too long, but it may have worked." Look at the list before a retry. |
| `import_failed` | 500 | "We could not bring in the messages, and nothing was saved. Try again." Look for `team_chats.ingest_failed` and for an error in the log. |
| `zip_bad`, `zip_encrypted`, `zip_no_chat`, `zip_many_chats` | 422 | The file is damaged, has a password, holds no chat, or holds more than one chat. Export the group again. |
| `unknown_reader`, `inactive_reader`, `no_readers` | 422 | A person on the list is not an active member, or the list is empty. |
| `store_failed` | 503 | "That did not save. Try again in a minute." |

The codes of the files of a group (`team_chats.md` §7.15.6). `team_chats.file_send_slow` means that a reader did not take a file in 120 seconds. The server then also writes "ASGI callable returned without completing response". A line under 1.1 Mbit/s is too slow for a file of 16 MB.

| Code | Status | What it means |
|---|---|---|
| `no_file` | 404 | The file is gone, or it is of another group. A delete, a Forget or the end of the period removes it. An unlink and a Disconnect remove a file of the live number, and they keep a file of an export. |
| `no_bytes` | 409 | Metorite has the message and not the file. `state` says why: `too_large` (over 16 MB), `org_full` (the company is at its limit) or `failed`. |
| `store_failed` | 503 | The bucket is off or does not answer. The log line is `team_chats.file_read_failed`. |
| `busy` | 503 | Too many files open at one time: 2 for a member, 4 for a company, 8 in total. Try again in a moment. |

## 6a. Connect WhatsApp: the settings and the door (TC-WA-1)

`project-docs/specs/team_chats.md` §7.12 owns the design. The link service `apps/services/wa_group_trial` holds one linked device for each org. It calls the gateway on loopback, and the gateway calls it on loopback.

| Setting | Default | What it does |
|---|---|---|
| `TEAM_CHATS_CONNECT_ORGS` | empty | The flag. A comma list of org ids, or `*`. An org needs `TEAM_CHATS_ORGS` too. A reload applies a change. Only the owner flips it (`work_plan.md` §6 D4). |
| `TEAM_CHATS_VOICE_ORGS` | empty | The flag of the voice notes (`team_chats.md` §7.11). A comma list of org ids, or `*`. An org needs the two flags above too. On, the audio goes to a speech service, and the org pays. A reload applies a change. Only the owner flips it. |
| `TEAM_CHATS_FILES_ORGS` | empty | The flag of the photos and the files (`team_chats.md` §7.15). A comma list of org ids. An org needs the first two flags too. On, the gateway keeps each photo and file of a linked group. With `OBJECT_STORE_ENABLED` off, the bytes go to Postgres, so never set `*` then. Before the first flip, read `VmHWM` of the link service with a paired device and one file of 16 MB. It must stay under 400 MB. A reload applies a change. Only the owner flips it. |
| `TEAM_CHATS_REPLY_ORGS` | empty | The flag of the answers of Mira in a group (`whatsapp_assistant_channel.md` §19.3, FO-71b). A comma list of org ids, or `*`. An org needs the first two flags too. Off, the gateway stores no tag. A reload applies a change. Only the owner flips it. |
| `WHATSAPP_TEAM_NUMBER_ORGS` | empty | The flag of the messages to the own team through the linked number (`team_chats.md` §7.12.8, WN-10). A comma list of org ids, or `*`. An org needs the first two flags too, and an admin turns "Send to the team" on. A reload applies a change. Only the owner flips it, because WhatsApp can block the number. |
| `WA_GROUP_TRIAL_SECRET` | empty | The key of the wire. The service holds the same value. Empty closes the door, and the control client calls nothing. |
| `WA_GROUP_TRIAL_CONTROL` | `http://127.0.0.1:8096` | The control address of the service. The client refuses an address that is not loopback. |

**A gateway that is rolled back alone is safe.** The service marks a tag with the field `mentions_me`. A gateway of before FO-71b refuses that field with a 422. The service then sends the same message again with no tag, so no message waits. The tags of that time are lost, and Mira does not answer them.

To turn Connect WhatsApp off for one company, take its org id out of `TEAM_CHATS_CONNECT_ORGS`. The door then answers a signed 404, and the service drops the messages of that org. The history stays.

The door writes one line for each request: `team_chats.wa_door`. Its fields are `path`, `status`, `code`, `organization_id` and counts. No line holds a message, a name, a phone, a group id, a device id or a QR code.

| `code` | Status | Meaning |
|---|---|---|
| `stored` | 200 | The door stored the messages, or held them already. |
| `not_linked` | 200 | No admin of the org linked the group. The door stored nothing. |
| `device_mismatch` | 200 | The device of the request is not the device of the org. The door stored nothing. |
| `row_fault` | 200 | The store refused one row. The door stored nothing. |
| `gap` | 200 | The service reported a hole. Field `gaps` is the count of new rows. |
| `event_paired`, `event_connected`, `event_disconnected`, `event_logged_out`, `event_banned` | 200 | A change of the device. Field `changed` is 1 when a row changed. |
| `closed` | 404 | The flags do not hold the org. Nothing changed. |
| `flood` | 503 | The org sent more than 1,200 messages in one minute. The service tries again later. |
| `db_fault` | 503 | The database did not answer. The service tries again later. Look for `team_chats.wa_door_db_fault`. |
| `bad_signature`, `bad_envelope` | 401 | The time, the signature or the seal is wrong. Check that both sides hold the same secret, and that the clocks agree. |
| `bad_body` | 422 | The body does not fit the schema of `contract/v2`. |
| `too_large` | 413 | The body is larger than 1 MiB. |
| `not_loopback`, `no_secret` | 404 | The peer is not loopback, or the secret is empty. |

Two more lines can show. `team_chats.wa_door_cap_unavailable` says that Redis did not answer, and the door took the message with no count. `team_chats.wa_control` is one call of the control client, with `path`, `status` and `code` (`ok`, `refused`, `bad_answer`, `unavailable` or `try_again`). `try_again` says that the store of the service did not open for a pairing. Ask the admin to try again in a minute.

## 6b. Connect WhatsApp: the page (TC-WA-3)

An admin of an org on both flags sees **Connect WhatsApp** next to **Add a group**. A member who is not an admin sees nothing. These are the steps of the admin:

1. Click **Connect WhatsApp**. The dialog shows the state of the number.
2. Click **Connect WhatsApp** again. Read the words of the risk, and tick **I read this**.
3. Click **Show the QR code**. On the phone of the company, open WhatsApp. Tap **Settings**, then **Linked devices**, then **Link a device**. Scan the code. The page asks for the state each 2 seconds, and a new code replaces the old one.
4. The dialog shows **Connected** and the name of the number, then the groups of the number.
5. Click **Pick** on a group. Name who can read it, and choose how long to keep the messages. Post the notice in the group, and tick **I posted this notice in the group**. Click **Link group**.
6. A group whose name matches a group from a file offers **Join the history from the file**. Then the new messages go to that group, and it keeps its time.

A second admin who opens the dialog while a pairing runs sees "A connection is in progress", and no QR code. A pairing that the service ended frees the number after 10 minutes.

**Unlink** stops the new messages of one group. **Disconnect** logs the number out. In both cases the messages that are here stay until an admin removes the group.

The two acts also delete photos and files (`team_chats.md` §7.15.4). **Unlink** deletes the ones that the number brought to that group. **Disconnect** deletes the ones that it brought to each group. The ones from an exported file stay, and so does each copy that a person saved. The page and the chat tool ask before the act, and they say how many files go (§7.12.9). An org that left `TEAM_CHATS_FILES_ORGS` still has its files, and the two acts delete them. The question then shows too. An **Unlink** of a group with no such file asks nothing.

| State on the page | What the admin does |
|---|---|
| Not connected | Click **Connect WhatsApp**. |
| Connecting | Scan the code, or click **Cancel**. |
| Connected | Pick the groups. |
| "WhatsApp logged this device out" | Click **Connect again**, and scan a new code. |
| "WhatsApp blocked or banned this number" | Use another company number. Read the words of the risk again. |

The routes are `/team-chats/whatsapp` and its six sub-paths (`team_chats.md` §7.12.6). Each answer holds `Cache-Control: no-store`. The page writes the line `team_chats.wa_page_control` when the service gave no good answer. It holds the `code` only. The page then says "We cannot reach WhatsApp now" (`wa_unavailable`) or "WhatsApp did not start" (`try_again`). Check that the service runs and that both sides hold the same `WA_GROUP_TRIAL_SECRET`.

The audit rows are `org.team_chat_wa_pairing`, `org.team_chat_linked`, `org.team_chat_unlinked` and `org.team_chat_wa_disconnected`. No row holds a title, a group id or a QR code.

## 6c. Connect WhatsApp: the cap of numbers

The link service of one box holds 20 numbers at most, and one for each company. A pairing that shows its QR code counts too, until it ends. A number that WhatsApp logged out or banned does not count.

Past the cap, the service pairs no more numbers. The admin reads "We cannot connect more numbers now. Try again later." Nothing changes for the companies that are connected. On a box with self-sign-up, any new company can take a place.

**See it.** On Metorite, each log line `team_chats.wa_control` with `path=/v2/pair` and `status=429` is one refusal. This command on the box counts the numbers, and it leaves out each number that WhatsApp ended:

    sudo sh -c 'grep -L "\"ended\":" /var/lib/acb-wa-group-trial/devices/*/state.json | wc -l'

On Aroh, there is no shell, and `infra.sh logs` does not show that line. Read `devices=` of the `AROH-WA` line of the last release. It counts the ended numbers too, so the true count can be lower.

**Raise it.** Do it in one pull request, for the two boxes, in `deploy/hostinger/acb-wa-group-trial.service`:

1. Add the line `Environment=WA_GROUP_TRIAL_MAX_DEVICES=<cap>`. The value is from 1 to 200.
2. Raise `MemoryMax` and `GOMEMLIMIT` by 20 MB for each number above 20. Now `MemoryMax` is 512 MB, for 20 numbers. Two large voice notes at one time took 430 MB in a test, so never use the free part for more numbers.
3. Change the two numbers in this section too, and the 512 MB in `tests/unit/test_unit_hardening.py`. The tests fail until all of them agree.
4. Merge it. The next release of each box installs the unit file and restarts the unit. Each number then connects again.

## 7. Common questions from an admin

**The file is too big.** Export the chat again and choose **Without media**. The limit is 30 MiB.

On `TEAM_CHATS_FILES_ORGS`, the page opens the zip in the browser (`team_chats.md` §7.15.9). The limit of a zip is then 256 MB, and the steps say **Include media**. A photo or a file over 16 MB does not come in. When the run stops, bring in the same zip again. It sends only what is missing.

**What does "4/5" mean?** A phone writes 4/5 for the 4th of May or for the 5th of April. The file does not say which. The page asks the admin to choose. The code is `date_order_unknown`.

**The import timed out.** The import may have worked. The admin looks at the group list before a retry. A second try of a new group can make the group twice. See "The same group twice".

**A newer export.** Open the group menu and choose **Bring in a newer file**. The import skips the messages that the group already has.

**The same group twice.** The second import to **Add a group** with the same title gets `title_taken`. With another title, it makes a second group. The admin removes the extra group (section 2).

**The time zone of the phone.** The times in the file are in the zone of the phone. The dialog asks for the zone and shows it. A later file may come from a phone in another zone. The admin changes the zone in that dialog.

**A member left and came back.** The member needs to be named a reader again. The admin opens **Change who can read it** and names them.

**"What happened" shows nothing.**

It needs five things:

- The job queue runs.
- The Router is on.
- The group has a reader.
- The group has an active payer: the member of the newest import whose member is active, else the admin who linked it from Connect WhatsApp (D-TCH-11a).
- The company has credits.

Check `team_chats.insights_end` for the `reason`. When each member who added a file has left, and the admin who linked the group has left too or there is no such admin, the job does not read it. An admin adds a file or links the group, and it goes on.

**A live group and the cap of the day.** A group that is linked from Connect WhatsApp never ends. So the job calls the model each day for each busy group. Only the cap of the org bounds that cost: 100 calls in a UTC day (`gateway/jobs/daily_cap.py`). At the cap, the job ends with the reason `daily_cap` before the call. The cursor of the group does not move, so the next day reads the same messages.

A purge of the linker clears `linked_by`. The job then reads the group no more, until an admin links it again.

## 8. Mira's demo check

The owner runs this check once, with one real group, on Hathi Labs only. No real model has answered these questions yet, because the build machine has no key. The tests ran with a stub.

Ask Mira these five questions:

1. What happened in `<group>` this week?
2. Did anyone promise something to `<customer>`?
3. What did `<person>` say about `<thing>`?
4. Is any question still open in `<group>`?
5. Show me the message where the date changed.

A good answer does all of these:

- It names the person and the day.
- It has a link to the message.
- It says up to which day the history goes.
- It never says that nobody said that, when the search stopped early.

Then a colleague who is not on the list asks question 1. Mira must say that they read no such group. Nothing in the answer may hint that messages exist.

## The files of the groups (FILES-1a)

These log lines need a person. Each one holds the org id and counts.

| Line | What it means | What to do |
|---|---|---|
| `team_chats.files_orphans_kept` | The bucket holds objects that no row names. The sweep keeps them. | Ask first if the database was restored or if it is a reduced copy. Bring the rows back then. Else delete the objects under `<org>/team-chats/` by hand. |
| `team_chats.files_purge_incomplete` | The purge of an org ended, and some of its objects may stay. | Delete the objects under `<org>/team-chats/` by hand. No later sweep visits that org. |
| `team_chats.files_kept_after_disconnect` | The number is out, but the photos and the files that it brought stay. | Find the cause in the logs of the database. Then run the statement below for that org. The sweep deletes the objects. ⚠️ Do not delete each row of the org, because the files of an export stay (D275 point 2). |
| `team_chats.files_clock_skew` | The clock of the bucket is more than 5 minutes ahead of the database. | Fix the clock. The sweep keeps the orphans until then. |

The statement for `team_chats.files_kept_after_disconnect`. It takes only the files of the live number. Use a session that can write, and read the count before the `COMMIT`. `DELETE 0` means that the tenant is not bound, or that no such file is left.

```sql
BEGIN;
SELECT set_config('app.tenant_id', '<org id>', true);
DELETE FROM team_channel_files f
 USING team_channel_messages m
 WHERE f.organization_id = '<org id>'
   AND m.organization_id = f.organization_id
   AND m.channel_id = f.channel_id
   AND m.id = f.message_id
   AND m.source = 'trial';
COMMIT;
```
