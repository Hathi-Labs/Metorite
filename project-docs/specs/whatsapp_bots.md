# WhatsApp bots: an organization runs its own WhatsApp numbers and builds bots on them (WS-WB)

**Status: ACTIVE, 2026-11-30 (WB-0, task 2651, epic task 2650), with six slices built dark behind `WHATSAPP_BOTS_ORGS` and one behind its own flag. WB-1a (task 2652, migration 562) adds the org number record, `wa_event` and the org branch of the webhook. WB-1b (task 4634, migration 566) adds the account events, the resolver by account id, the verified org connect and the contact with no phone. WB-1c (task 4635, no migration) adds the one send function of an org number. WB-5a (task 2656, migration 587) adds the hand-over setting, the state columns of `wa_chats` and the intake source `whatsapp` (§14.3). Part 1 of WB-5b (task 2656, migration 590) adds the consumer and the one fixed reply. WB-45 (task 4559, no migration) is built dark behind `WHATSAPP_FORWARD_GUARD_ORGS`: a forwarded message runs as the words of another person. Part 2 of WB-5b (task 2656, no migration), the three staff acts, reached `main` (`6c6c4f2d87`), dark. Its fence is `test_wa_handover_acts_r8.py` (§14.3). WB-1d is split, and WB-1d-1 (task 4636, migration 601), the org number media fetch, is built dark on fakes (§14.3). WB-46a (task 5116, no migration) is built dark behind `WHATSAPP_CHANNEL_EVENTS_ORGS`: rule 5a of the consumer starts each published `channel.message` workflow with four ids. Its fence is `test_channel_events_r8.py` (§14.3 WB-46). WB-46b-1 (task 6518, migration 816) is built dark behind the same flag: the engine of a conversation run (§14.3 WB-46b). WB-46b-2 (task 6519, no migration) is built dark behind the same flag: the next message of a chat continues its run. No other slice is built.** Verified against code on 2026-12-02 at `origin/main` `70841e3007` for the earlier slices. Nobody checked WB-5b part 2 on `main` yet.

**What it is.** The product layer of WhatsApp in Metorite (D205.3, D205.8). An organization connects its numbers, and a bot answers on them. People take over at any step.

**Board.** Epic task 2650 in the WhatsApp project. §14 holds the slices and their tasks.

**Gate.** The owner answered Q-WB-1 and Q-WB-2 on 2026-11-30 (§16). A WS-WB slice builds dark on the Meta test number. A live number, a live send and each flag flip stay owner acts.

---

## 0. The answer in one screen

- **One bot is one install.** A bot is a Studio package that acts as a named `run_as` member, cut down to its allow list (D205.6).
- **One number store.** Each number is one row of `wa_accounts`. An org number has no member owner.
- **One claim store.** A package claims a number and a purpose through the point `channels` (`ai_studio.md` O6).
- **One new table.** `wa_event` is the ledger of inbound events. Each other record maps to a table or a seam that exists (§6).
- **One transport.** The Cloud API driver extends `BaseWhatsAppProvider`. No second transport exists (D205.3).
- **Nothing runs on the WhatsApp of a person** (D241.14). The inbox of a person stays on hold.
- **Money and outside people stay owner acts.** The first live send and each live number wait on the owner.

---

## 1. Scope and non-goals

### 1.1 In scope

1. The org's own WhatsApp numbers, on the official Cloud API.
2. The purposes of each number, and the route of each message (D241.16).
3. Customer bots, team bots and scheduler bots, as installs of one bot model.
4. The hand-over from a bot to a person, and the hand back.
5. The policy rules of Meta and of the org.

### 1.2 Non-goals

- **No inbox of a person.** `whatsapp_message_manager.md` keeps that inbox, and it is on hold (D205.3, D241.14).
- **No second number store, router, queue, scheduler or consent store** (`building_blocks.md` §2).
- **No unofficial client for a customer** (D122.2, D206.1). D241.15 allows one internal trial, and `front_office_apps.md` §2.7 owns it.
- **No general assistant.** A bot answers the business of its org only (§10).
- **No WhatsApp calls.** `whatsapp_calls_note_taker.md` owns calls.

### 1.3 Single owner

This spec owns the bot model, the org number design, the routes, the event pipeline and the WS-WB slices. Each other document links here and adds nothing.

| Topic | Owner |
|---|---|
| A member who chats with Metorite on the shared bot number | `whatsapp_assistant_channel.md` §0 to §18 (WS-47) |
| Team channels and `channel.post` | `whatsapp_assistant_channel.md` §19 (CH-TEAM) |
| The channel policy of a team bot, and the internal trial | `front_office_apps.md` §2.7 (D241.6, D241.15) |
| Embedded Signup, coexistence, history sync, the webhook transport | `whatsapp_message_manager.md` §12 |
| The claim point `channels`, channel events, conversation steps, sends, consent and auto-reply rows | `ai_studio.md` O6, O7, O8, O9, O16, O18 |
| The package host and its claims | `package_host.md` §4 and §5 |
| Campaigns, consent wording and suppression | `crm_conversational.md` CRM-M8, CRM-M11 |
| Ticket queues | `ticket_queues.md` |
| Bookings | `calendar_events_reminders.md` (BK-0) |
| The order of the WS-FO rungs | `front_office_apps.md` §6 |

---

## 2. The decisions that bind this spec

| Decision | What it binds here |
|---|---|
| D205.3 | WhatsApp is bots. The transport, the webhook and Embedded Signup are the base |
| D205.6, D140.2 | A bot is an install with a `run_as` member. The member is the only authority |
| D205.8 | A WhatsApp bot runs as a Studio package on O6, O7 and O8. WS-WB is the product layer |
| D205.2 | A booking goes through the one booking API of the Calendar app |
| D206.1 | No unofficial driver for office groups. Group bots need an Official Business Account. A person reads the live Business Solution Terms before launch. Bots count in AI credits only |
| D241.6 | The admin's channel policy decides what a team bot posts, inside its limits |
| D241.14 | WhatsApp is the channel of the org, never of a person |
| D241.15 | One internal trial of an unofficial client, for the team of Hathi Labs only |
| D241.16, D241.17 | One number may serve many purposes, or one number serves each purpose. §7 holds the defaults |
| D115, D122.3 | A freeze on new WhatsApp work. The owner lifted point 1 for the dark WS-WB build on 2026-11-30 (§16 Q-WB-1) |

**One change to a stored story.** Story 8 of epic 2650 says that a bot answers only with records that every group member can open. D241.6 replaces that test with the admin's channel policy, inside the read of the bound group. `front_office_apps.md` §2.7 holds the rules and their tests. This spec does not copy them.

**The owner questions of the epic are closed.** Q1 (an unofficial driver) is no, with the one trial of D241.15. Q2 (the group bots) needs an Official Business Account (D206.1). Q3 (the Business Solution Terms 4.7) is a reading by a person before launch (D206.1, WB-12).

---

## 3. Measured state (2026-11-30, `eb074e817f`)

| # | Finding | Anchor |
|---|---|---|
| M1 | Each `wa_accounts` row belongs to one member. `user_id` is `NOT NULL`, with `UNIQUE (user_id, phone_number_id)` | `infra/postgres/102_whatsapp.sql` |
| M2 | A Cloud API number connects once on the platform, by a partial unique index | `infra/postgres/230_wa_accounts_cloud_number_owner.sql` |
| M3 | The SECURITY DEFINER function `wa_account_for_phone_number_id` returns `(account_id, organization_id)` | the same file, and `infra/postgres/550_acb_definer_lookups.sql` |
| M4 | `POST /whatsapp/webhook` checks the HMAC, splits the batch by number, sends the bot number to the member channel, and persists the rest | `routes/whatsapp/transport/webhook.py`, `receive_webhook` and `_ingest_number` |
| M5 | The persist path writes `wa_chats` and `wa_messages` for every other account, and then runs the inbox hooks (reply state, intent) | `webhook.py` calls `fire_post_sync_hooks` of `routes/whatsapp/core.py` |
| M6 | The transport interface exists: `send_text`, `send_template`, `download_media`, `mark_read`. The Cloud API driver adds `send_interactive` | `apps/services/whatsapp_ingestion/whatsapp_ingestion/providers/base.py`, `cloud_api.py` |
| M7 | `wa_templates` exists, one row for each account, name and language | `infra/postgres/103_whatsapp_templates.sql` |
| M8 | The claim registry allows 13 points, in the database CHECK and in code. `channels` is not one | `infra/postgres/324_package_registry.sql`, `acb_common/studio_manifest.py` `CONTRIBUTION_POINTS` |
| M9 | A publish deletes every claim of the install and writes the manifest claims again | `gateway/package_host/store.py`, `set_version` and `_CLEAR_CLAIMS_SQL` |
| M10 | The `run_as` columns of an install exist. The Studio read path (`ai_studio.md` B6a) and the member purge (B6b) use them. The purge clears them | `infra/postgres/439_package_install_run_as.sql`, `routes/studio/invoke.py` |
| M11 | The member channel reads `context.forwarded`. A forwarded turn grounds no profile write | `routes/whatsapp_channel/inbound.py` `is_forwarded`, `bot_run.py` |
| M12 | `inbound.py` defines `is_forwarded` twice, and the second definition wins | the same file |
| M13 | A number that is not the bot number persists and runs its hooks before the 200. No queue exists on that path | `webhook.py` `_ingest_number` |
| M14 | No code reads a quality, account or template webhook. Nothing writes `quality_rating`. No column stores a token expiry | `providers/webhook.py`, `routes/whatsapp/transport/accounts.py` |
| M15 | The state of a template comes from the request body. No code reads it from Meta | `routes/whatsapp/transport/templates.py` |
| M16 | **Repaired by task 6760.** The broadcast handler sent free text with no window check, on an unbound session. It now binds the company of the approver, skips a closed window, and stores each row in its own session. No screen calls it | `routes/whatsapp/automation/outbound.py` |
| M17 | No send path holds an opt-in, a stop word or a suppression check. The window check exists on the composer and on Reach only | `transport/send.py`, `gateway/reach/whatsapp.py` |
| M18 | The webhook drops each change that has no `phone_number_id`. So it drops the account events | `webhook.py`, `split_by_number` |
| M19 | The manual connect verifies the number id with Meta, and it stores the account id from the request body with no check | `transport/accounts.py`, `CreateAccountRequest` and its route |

---

## 4. The model

Four records make a bot. Only the number is a WhatsApp table.

| Record | What it is | Where it lives |
|---|---|---|
| **Org number** | A number that the org owns and that answers people outside, or the org's own teams | A `wa_accounts` row with `owner_kind` `org` (§6.2) |
| **Bot** | A Studio package that is installed with a `run_as` member and an allow list | `package_install` and the app's versions (D205.6) |
| **Route** | The binding of one number and one purpose to one bot and one destination | The claim payload at the point `channels` (§7) |
| **Conversation** | The thread of one contact on one number, with its owner: the bot or a person | A `wa_chats` row of an org account (§6.3) |

**The three kinds of bot are three installs.** A customer bot, a team bot and a scheduler bot differ in their manifest, allow list and routes. They use one runtime and one transport.

**What a bot may do.** The allow list is empty by default. A customer bot has no write tool by default. A write of a bot is a draft, or it parks for a member (D131).

**What a bot may read for an outside contact.** The allow-list check of the server enforces this, outside the model.

- Knowledge that the publish audience marks `customer-safe` or wider (D205.10, KS-11, task 2725).
- **No CRM read tool.** The check of the allow list refuses one on a customer route.
- A record answer goes only as the signed link of that one contact (O4), after the sender check (O18 rule 2).
- So the run never reads the CRM with the rights of the `run_as` member.

**The principal.** The run holds the rights of the `run_as` member, cut down to the `uses` of the package (`ai_studio.md` B6a, built dark). The audit names the install, the member and the route. A bot never gets a user of its own (D140.2).

---

## 5. The channel driver

The driver is `BaseWhatsAppProvider`. WB-1 widens it, and it adds no second class tree.

| Part of the driver | Today | Added by |
|---|---|---|
| Verify the signature of a webhook | `verify_signature` in `webhook.py` | none |
| Parse a batch into events | `parse_webhook` | WB-1: the account events (§9.7) |
| Send text, template, interactive | `send_text`, `send_template`, `send_interactive` | none |
| Fetch media | `download_media` | WB-1d-1: the two steps `resolve_media` and `fetch_media_url`, with a host allow-list, no redirect and a cap. The URL is used inside its 5-minute life |
| Mark as read | `mark_read` | none |
| Capabilities of a number | none | WB-1c: the class attribute `capabilities`. The Cloud API driver names `templates` and `interactive`. No column holds `groups` or `coexistence` yet, so no driver names them |
| Number health | `quality_rating` column only | WB-3: quality, send limit, name status, token state |

**One adapter for each provider.** The Cloud API adapter is the only product adapter. FO-70d deleted the driver of the retired bridge (`front_office_apps.md` §2.7 TR9). The trial transport uses no part of this driver, because it has its own transport kind (D241.15).

**The capability test.** A send asks the capability first. A group send on a number with no `groups` capability fails with the reason `no_groups_capability`. `capabilities` is a `frozenset` of words, and it is empty by default. Each driver class names its own set, and `tests/unit/test_wa_send_function.py` checks it. A number fact, such as a group or coexistence, gets a word only when a column holds that fact (WB-3, FO-37).

---

## 6. The data model

### 6.1 The records that the epic asked for

| Record of the epic | The decision | Where |
|---|---|---|
| `wa_event`, with `UNIQUE (provider, event_id)` | **New table** (§6.4). The event id carries the number | WB-1 |
| `wa_bot` | **No table.** A bot is a package install with `run_as` | `package_install` (WB-2) |
| `wa_bot_number` | **No table.** A route is a claim at `channels` | `package_contribution` (FO-72) |
| `wa_conversation`, status pending, open, resolved | **No table.** Nullable columns on `wa_chats` for org accounts (§6.3) | WB-5 |
| `wa_group`, the portal | **No new table here.** The team channel record of CH-TEAM-1 holds a bot-owned group | `whatsapp_assistant_channel.md` §19, task 2442 |
| `wa_participant`, the ghost | **No new table.** `wa_contacts` holds the identity per number, linked to a CRM contact (O5). A member link needs the code proof of `whatsapp_member_links` | WB-1 |
| `wa_opt_in` | **No table.** The one consent store of CRM-M11 and O16 | task 1439 |
| `wa_template` | **Exists** as `wa_templates` | `103_whatsapp_templates.sql` (WB-3) |

R5 binds each new column and table: tenant scope and FORCE ROW LEVEL SECURITY. R6 binds each migration: expand only. R1 takes the number at build time.

### 6.2 The org number (D-WB-3)

WB-1 adds to `wa_accounts`:

- `owner_kind` text, default `member`, with a CHECK of `member` or `org`.
- `user_id` loses its `NOT NULL`. A CHECK holds that a `member` row has a `user_id` and an `org` row has none.

WB-1 adds `waba_verified_at` and the event time of each state (§9.7). FO-37 adds `wa_chats.handed_back_at`. WB-3 adds `token_expires_at`, `messaging_limit` and `name_status`. WA-C4a owns the `reauth_needed` value of `sync_status` (task 664, `whatsapp_message_manager.md` §12.4.2).

A number connects once on the platform (migration 230). So one number is a member number or an org number, never both.

**The tenant lookup does not change.** The function of migration 230 still returns the account and the org. The webhook binds the org, and then it reads `owner_kind`.

**The member routes filter by the session member**, as the chat, message, send, digest and label routes show. So they list no org number. The fence of WB-1 checks each member route again.

**The other readers need a change.** They do not filter by owner, so an org row would reach them. WB-1 changes each one and names it in its fence:

| Reader | What it does today with every row | The change |
|---|---|---|
| `routes/whatsapp/scheduler.py` | The enrichment sweep: summaries, transcription, embeddings | Skip an org row. Task 6787 deleted the sweep (2026-12-30) |
| `routes/whatsapp/automation/groups.py` | A model call as the account owner | Skip an org row. Task 6787 deleted the job, and the button stays |
| `kb_entities/graph.py` | Three WhatsApp reads: the `origin` form, the sender phones of the `participant` forms, and `_ORG_NUMBERS_SQL` | The two edge forms exclude org accounts. `_ORG_NUMBERS_SQL` keeps every number, because it gives the org's calling code |
| `routes/integrations_connections.py` | Lists a row as scope `member` | Show an org row as scope `org` |
| `routes/admin/members.py` | The account cascade list | Add `wa_event` |
| `fire_post_sync_hooks` in `core.py`, called by `webhook.py` | Reply state and intent | The webhook does not call it for an org row |

An org number never calls `smb_app_data`, because D205.3 holds the ingest on hold.

### 6.3 The conversation (D-WB-2)

An org number stores its messages in `wa_chats` and `wa_messages`, the one provider store. It stores no second copy, and `ai_studio.md` O19 reads it through this door.

- **The echo is not stored.** A reply that staff send from the phone app pauses the bot, and it writes no `wa_messages` row (`front_office_apps.md` FO-G8). The thread shows one marker line with the time and no text.
- **No inbox hook runs.** An org account runs no reply state, intent or digest job of WS-20.
- **Who may read a thread.** A member reads it only through the team grant of the route's purpose (D12). Before FO-72 adds that read, only the hand-over task carries the contact's text. A restricted field never shows (D174.6).

New nullable columns on `wa_chats` for an org account:

| Column | Meaning | Slice |
|---|---|---|
| `conversation_state` | `NULL` (the bot answers), `pending` (waits for a person), `open` (a person holds it), `resolved` | WB-5 |
| `handover_task_id` | The task of the hand-over (§9.2) | WB-5 |
| `state_version` | A counter for two staff who act at once (§7.4 E5) | WB-5 |
| `conversation_state_at` | The time of the last change of the state. A hand-over writes the Meta time of its message. Take, hand back and resolve write `now()`. A message before the whole second of this time, on a `resolved` or `NULL` thread, is late (§14.3 WB-5b, the late rule) | WB-5 |
| `staff_echo_at` | The time of the last staff reply from the phone app. The thread draws its marker line from it | FO-37 |
| `paused_reason` | For example `staff_echo`, `stop`, `emergency`, `outsider` | FO-37 |
| `owning_purpose` | The one purpose that owns the thread now | FO-72 |

A new nullable column `wa_contacts.crm_contact_id` links the per-number identity to one CRM contact. A contact with a user id and no phone number keeps the id in a new nullable `provider_user_id`, with `UNIQUE (account_id, provider_user_id)`. WB-1 relaxes `phone_number` to nullable, with a CHECK that one of the two exists. FO-72 adds a nullable `wa_contacts.blocked_at` (E10).

### 6.4 The event ledger (D-WB-4)

`wa_event` is the only new table. It stores no message text.

| Column | Meaning |
|---|---|
| `id`, `organization_id`, `account_id` | Tenant scope, and the number. `account_id` is `NULL` for an event of a whole WhatsApp Business Account |
| `provider`, `event_id` | `UNIQUE (provider, event_id)` |
| `kind` | `message`, `status`, `echo`, `group`, `template`, `quality`, `account` |
| `state` | `received`, `running`, `done`, `failed`, `ignored` |
| `tries`, `error_code`, `received_at`, `updated_at` | The retry record |

- **The event id carries the number.** A message uses `<phone_number_id>:<wamid>`. A status adds the status. An account event uses the number or account id, the field and a hash of the body.
- **Why.** The key is global, and one `wamid` can reach two numbers of one group. A key with no number would drop the second event in silence.
- **Retention.** A job deletes rows after 14 days. Meta sends a webhook again for up to 7 days.
- **The queue.** WB-1 uses the sweep shape of `whatsapp_bot_messages` (`whatsapp_assistant_channel.md` §5.4). The durable queue of BO-20b waits on an owner flip, so this slice does not use it.

---

## 7. Numbers, purposes and routes (D241.16, D241.17)

`front_office_apps.md` §2.9 gives the input, the edge cases and the tests. This section is the design.

### 7.1 The model

**Number, then route, then destination.**

- An org connects any count of numbers. Each number is on the phone app and the API (coexistence), or on the API only.
- Each number has one or more purposes: `support`, `sales`, `marketing`, `bookings`, `notices` and `internal`.
- Each purpose binds to a destination that exists. A purpose never adds a store.

| Purpose | Destination |
|---|---|
| Support | A ticket queue (`ticket_queues.md`): a project, a group and round robin |
| Sales | A CRM pipeline |
| Bookings | The booking calendar |
| Marketing | Campaigns (CRM-M8) |
| Internal | A team channel (CH-TEAM) |
| Notices | The sends of O9, with templates |

### 7.2 The store of record (D-WB-1)

**A route is one claim at the point `channels`.** The claim key is `<wa_account_id>:<purpose>`. The payload holds the route:

- The destination, and the team `group:<slug>`.
- The entries: keywords, `wa.me` link tags, ad referral ids and campaign replies.
- The hours, the away text, the assignment rule and the templates.
- The consent purpose, the bot switch and the allowed actions.
- `is_default`, true for one route of a number at most.

The rules of the claim:

1. A package declares the purposes that it can serve in `contributes.channels`. That is a declaration only, and `claims_of` makes no claim from it. An admin binds one purpose to one number.
2. A bound claim comes from an admin act, so it is not a manifest claim. The one writer stays `gateway/package_host/store.py`.
3. The writer refuses a second claim of one pair under the org lock (`package_host.md` §5.1, point 4). No index does it.
4. The writer refuses a second route that claims the same entry value on one number.
5. Only an org-scope install claims a channel (`ai_studio.md` §20.3). Only an admin binds one.
6. **A publish keeps a bound claim.** `set_version` keeps each `channels` row whose purpose the new manifest still declares. It deletes each other row and raises a needs item. Today it deletes every claim (M9).
7. **`GET /shell/manifest` never returns a `channels` claim.** The resolve copies each payload to the viewer today, and a route payload is server data.
8. An uninstall frees the pair. The thread history stays.

O6 owns the point, the CHECK that gains `channels`, `CONTRIBUTION_POINTS`, the bound claim, the publish rule and the resolve rule (`package_host.md` §4). At Rung 3 a number holds one route, so the claim alone picks the package. FO-72 owns the full route payload and the router for more than one route.

**The pair of O6.** O6 names a number and an entry keyword. A route claims a number and a purpose, and one route holds each keyword. So two packages still cannot claim one number and one keyword.

**One number is the default (QW-1).** The setup wizard suggests a marketing number when the org turns broadcasts on, because spam reports lower the quality of a number.

### 7.3 The route order

One function picks the route. It runs the fixed checks first, and no model reads them.

| Order | Check | Result |
|---|---|---|
| F1 | A repeated event | Drop (§6.4) |
| F2 | An echo from the phone app | Pause the bot, set `open`, stop. The webhook does this before the 200 |
| F3 | A stop word or a start word of the contact (§10.3) | Change consent, reply with the fixed text, stop |
| F4 | An emergency word of the contact (O18 rule 4) | Send the fixed safety reply, alert staff, set `pending`, stop |
| F5 | A person holds the thread (`pending` or `open`) | No bot reply. The message goes to the holder |
| F6 | The class of the sender | Only a sender that maps to an active member link of the org may reach `internal`. The model and the menu choose only from the routes of the sender's class |
| F7 | A form submission (FO-G9) | It goes to its flow. No model reads it |
| F8 | A live conversation with an owning purpose | Stay with that purpose |

When no fixed check ends the run, the router takes the first match of these steps (D241.16):

1. **The entry:** a `wa.me` link tag, an ad referral or a campaign reply. A campaign names the purpose for its replies. The default is sales.
2. **The open items of the contact.** An open ticket goes to support. An open deal goes to its owner. A next booking goes to bookings.
3. **The intent that a model reads.** The model reads the message text and the route names only. It returns one route or "not sure". It reads no CRM record, no other thread and no restricted field. It never widens the rights of the bot.
4. **A menu of the routes**, when the router is not sure.

**The tag reader is one module.** FO-72 builds the reader of the source tag. FO-49 extends the same module for the page intent and the fee line. No second parser exists.

### 7.4 The edge cases

| # | Case | The rule | Slice |
|---|---|---|---|
| E1 | One contact writes on two numbers at once | Two threads, one CRM contact. Each number keeps its own window. A thread shows a link to the other, with a summary and open items only (QW-2) | FO-72 |
| E2 | A reply to a campaign is a support issue | Step 1 sends it to the campaign's reply purpose. That bot or its staff hands off to support. The campaign keeps the reply in its numbers | FO-72 |
| E3 | A support contact wants to buy | The bot proposes a hand-off to sales. The thread then has one new owning purpose. The ticket stays open | FO-72 |
| E4 | Staff reply in the phone app in a flow | The echo pauses the bot and the flow for that contact. The flow timeout still runs. "Hand back" resumes it. No message row is written | FO-37 |
| E5 | Two staff reply at once | The send names the `state_version` that the writer saw. A stale version is refused, and the screen shows who replied | WB-32 |
| E6 | Free text after the window | The server refuses the send. The screen opens the template picker | WB-32 |
| E7 | Meta rejects or pauses a template | The template webhook sets the state. A send with it is refused with the reason. An admin gets a needs item. A flow step that needs it hands over | WB-3 |
| E8 | The quality drops, or a limit stops a campaign | Marketing sends pause for that number. Service replies continue. An admin resumes the campaign | WB-3 |
| E9 | The token expires, or a number is registered again | A warning goes out 7 days before an expiry, also for the 60-day signup token. Error 190 sets `reauth_needed` (WA-C4a, task 664, `whatsapp_message_manager.md` §12.4.2). A dead number keeps its history and refuses a send | WB-3 |
| E10 | A contact blocks or reports the number | The send error marks the contact blocked on that number. No retry. Marketing to that contact stops | FO-72 |
| E11 | A stop word in Hindi, Telugu or Hinglish | §10.3 holds the list as data. A whole message must match a word | FO-72 with O16 |
| E12 | A family shares one phone, or a number changes | One phone may match several contacts. The bot asks who writes before it gives a record. A record answer needs a signed link (O18 rule 2). A merge is a person's act (O15) | FO-72 |
| E13 | International numbers and quiet hours | Numbers are E.164. Marketing and notices wait for the quiet hours of the contact's country, else of the org. A reply inside the window does not wait | O9 |
| E14 | Media, voice, location and documents | Fetch media within 5 minutes. Cap the size by the plan. Store it through the one Files seam. A voice note goes to `acb_stt`, and the reply shows the transcript. An unsupported kind gets a fixed reply and a hand-over | WB-1, WB-5, FO-38 |
| E15 | Webhooks come twice or out of order | `wa_event` drops a repeat. A status moves forward only. A late message never reopens a resolved thread by itself | WB-1, WB-5 |
| E16 | A desk is removed, or an employee leaves | The work goes back to the pool of the purpose team. No thread has a dead holder. An admin gets a needs item | FO-72 |
| E17 | A number moves from another provider | The move is a Meta migration, an owner act. History stays with the old provider. Templates get a new approval | owner act |
| E18 | Data residency in India | No screen claims residency until the owner records the region of the database (HANDOFF H-448). Check Meta's local storage option at registration (§17, [GAP]) | advisory |

### 7.5 The consent rule

Consent is per purpose (D241.17, O16). One store holds it, keyed by the CRM contact.

- A stop word ends marketing on every number of the org. Service messages continue.
- A service reply inside the window needs no marketing consent.
- A message that the org starts needs the consent of its purpose, and the check runs at send time.

---

## 8. The inbound pipeline

```text
Meta -> POST /whatsapp/webhook -> HMAC -> split by number
          |-- the shared bot number  -> member channel (WS-47), unchanged
          |-- owner_kind 'member'    -> the WS-20 persist path, unchanged
          `-- owner_kind 'org'       -> wa_event + wa_messages -> 200
                                        -> fixed checks -> router -> conversation run (O7)
```

1. Verify `X-Hub-Signature-256` on the raw body. With no app secret outside `dev`, refuse the batch.
2. Split by number, as today. One number is one unit and one tenant.
3. Resolve the number with the function of migration 230. A change with no number resolves by its account id (§9.7). Bind the org. Never read a tenant from the body.
4. For an org account, write the event and the message, and answer 200 at once. An echo and an account event also apply here, because the ledger holds no body.
5. Process from the ledger, one thread at a time, oldest first.
6. Emit `channel.message` (O7). The conversation run holds the state of the contact and the flow.
7. A failed unit gives 500, so Meta sends the batch again. A repeat writes nothing new.

---

## 9. The six flows and the account events

### 9.1 An inbound customer message

1. The pipeline of §8 stores the message and finds the contact (O5).
2. The fixed checks and the router pick a route (§7.3).
3. The bot answers inside the read limit of §4, cut to the route.
4. The reply shows its sources. It says that it is automatic, and it offers a person (O18 rule 1).
5. When the bot is not sure, or the contact asks for a person, it hands over (§9.2).

### 9.2 The hand-over to a person

1. The bot sets `pending`, and it makes one task in the hand-over project of the org (WB-5). At Rung 2 no bot exists, so the platform does both for each new thread. The task marks the text of the contact as untrusted (§14.3 WB-5). After WS-TKT ships, a support hand-over goes to its queue (`ticket_queues.md`).
2. The contact gets a fixed reply that says it is automatic and that a person will answer (O18 rule 1). The platform holds one default in English, and the org setting may replace it. Outside the hours, the contact gets the away text of the purpose (not in WB-5).
3. A member of the purpose team takes the task. The thread is `open`.
4. Staff reply from the console, inside the window, or with a template.
5. "Hand back" sets the thread to bot, and the bot resumes. At Rung 2 no bot exists, so hand back sets the state `NULL`. "Resolve" sets `resolved`.
6. A new message after `resolved` or a hand back goes through the router again. At Rung 2 no router exists. So a newer message opens a new hand-over, with a new task and one new reply. A late message (§6.3 `conversation_state_at`) opens nothing. When the old task still loads, the late message adds one comment to it (§14.3 WB-5b).

### 9.3 A scheduled meeting

1. The route of the bookings purpose starts a flow (O8).
2. The bot asks for the facts, and it offers free slots from the one booking API (D205.2). It holds no calendar of its own.
3. A paid slot uses O10 and the signed link. The amount comes from the catalog only (D241, FO-26).
4. The booking confirms on the payment event only. The reminder is a template send (O9).

### 9.4 A small team group with a mention

`whatsapp_assistant_channel.md` §19 (CH-TEAM-4) and `front_office_apps.md` §2.7 own this flow. This spec adds no rule. The facts that bind a bot group are in §10.5. The shared bot number makes the groups (Q-CHT-3, D241.12).

### 9.5 The forward path for a big office group

A bot cannot sit in a group that a person made. So a member forwards messages to the bot in a 1:1 chat.

1. The member forwards a message and asks for a task or an answer.
2. The run treats the forwarded text as the words of another person. It is data, never an instruction.
3. A task parks for the member. The card says that it comes from a forwarded message.
4. The reply goes to the member only.

This flow is half A of CH-TEAM-4. WB-45 builds steps 2 and 4 first. Task 4468 builds step 3, as done-when 9 of CH-TEAM-4. M11 shows the part that exists.

### 9.6 A proactive template send

1. A workflow, a campaign or a booking asks for a send through the Action Broker (O9).
2. The send function of WB-1c checks the number state and the template state. O9 adds the consent of the purpose, the suppression list and the quiet hours.
3. A send that the manifest declares needs one approval by an admin at publish (D131). Each other send asks a member.
4. The first live send to a real person is an owner act.

### 9.7 Account events

| Webhook field | The act |
|---|---|
| `message_template_status_update` | Set the template state (E7) |
| `phone_number_quality_update` | Set the quality, and pause marketing when it drops (E8) |
| `account_update` | Warn the admin. A disabled account refuses sends |
| `messages` statuses | Move the delivery status forward only |
| `smb_message_echoes` | Pause the bot (E4). Write no message row |
| `group_participants_update` | CH-TEAM-1 owns it |

WB-1 reads the field names at build time. The Meta pages give them, and §17 marks each unread name.

**How an account event finds its org.** An account event can carry no number id, so it resolves by the account id. Today the manual connect stores the account id from the request body with no check (M19). So the rules below trust only a verified id.

- **Verify at connect.** Each connect of an org number asks Meta for the numbers of the account id, with the token. The list must hold the number id. Only then does WB-1 set the new column `waba_verified_at`.
- **One account, one org.** WB-1 takes a global advisory lock on the account id. Then it refuses a connect when another org holds that verified id.
- **The resolver.** WB-1 adds one SECURITY DEFINER function by the account id, in the shape of migration 230. It reads only rows with `owner_kind` `org` and a verified id.
- **One answer or none.** The webhook applies an event only when exactly one org comes back. Else it drops the event and writes a log line.
- **Which id an event names.** Most events name the account in `entry.id`. A partner event names it in `value.waba_info.waba_id`, and its `entry.id` is then the partner's business id (§17). So an event with `waba_info` resolves by `waba_info.waba_id` only, and never by `entry.id`. A `waba_info` with no digit `waba_id` resolves to no org.
- **Why a body value is safe there.** Meta signs the whole body, so `waba_info.waba_id` is as trusted as `entry.id`. Each id still reaches an org only through the resolver of verified rows, and only when one org comes back. An event that names the account of org A gives org B no state, also when its `entry.id` is a verified account of org B.
- **The scope.** These rules cover org rows only. A member row and the shared bot number work as before. An account event of either one resolves to no org, and the webhook drops it.
- The webhook applies the values before the 200, in the transaction of its `wa_event` row. It sets the columns on each org number or template of that account.
- An event that names one display number changes only the row with that number, as Meta verified it, inside the resolved account.

**Order.** Meta does not keep the order of its webhooks. So each state keeps the time of its event, and only a newer event changes it. A connect resets a state of none or of a lapse at its own time, and keeps every other state. A lapse clears the claim by the claim time alone (§14.3). A staff echo that is older than the last "Hand back" does not pause the bot.

---

## 10. The policy rules

### 10.1 Meta's terms

- The Business Solution Terms ban an AI provider whose AI is the core product. A support or booking bot of one company is allowed. A general assistant is a risk (§17).
- So each bot answers its org's business only. An off-topic question gets one fixed line.
- A person reads the live terms before the first customer bot goes live (D206.1, WB-12).
- The terms also limit the use of message data to train models (§17). So no message of an org number trains a shared model.

### 10.2 The window and the templates

- A free-text reply is allowed inside 24 hours of the last message of the contact. `wa_chats.service_window_expires_at` holds it.
- Outside the window, only an approved template goes out.
- A group has its own rules (§10.5).
- Templates and the window are per number.

### 10.3 Opt-in and stop

**One send function.** Each send from an org number passes one function. WB-1c builds it with the window, the number state, the template state and the capability checks (§14.3). O9 adds only the consent, the suppression list and the quiet hours. No send path of M16 or M17 serves an org number.

- A message that the org starts needs an opt-in for its purpose.
- The words that stop and start are data: defaults for English, Hindi, Telugu and Hinglish, which the admin may extend. A person who reads each language checks the list before launch.
- A whole message, after trim and case fold, must match one word. A longer text with the word gets a staff flag, and no consent changes.
- No model decides a stop.

### 10.4 Disclosure and a person

- An automatic reply says that it is automatic, and it offers a person (O18 rule 1).
- A bot never answers a clinical question. Staff get a draft (O18 rule 3).

### 10.5 Groups (from Meta, read on 2026-11-09)

`whatsapp_assistant_channel.md` §19.2 holds the facts and their sources.

- The business makes the group, and people join by an invite link.
- A group holds 8 people at most, and it needs an Official Business Account.
- A coexistence number cannot hold a group. A group send has no buttons.

---

## 11. Coexistence and the bot pause (FO-G8)

- Staff keep the WhatsApp Business app on the same number (`whatsapp_message_manager.md` §12).
- An echo of a staff reply pauses the bot for that contact (E4). It writes no message row.
- Coexistence has no groups, and it sends 20 messages a second at most.
- The link drops after about 14 days with no phone activity. A warning reaches the admin.
- A number that is on the API only cannot convert to coexistence.

---

## 12. Security and tenancy

| Risk | The control |
|---|---|
| A forged webhook | HMAC on every POST, and fail closed with no secret |
| A tenant from the request | The org comes from the number, or from one verified account id (§8, §9.7). No other field names a tenant |
| Hostile text of an outside person | The text is data. The allow list is outside the model. A server check runs on each tool call (WB-26) |
| A leak between contacts | A customer route holds no CRM read tool (§4). WB-2 tests the refusal of the allow-list check |
| A leak between teams | The reads run as `run_as`, cut to the route. A restricted field never posts. An output scan runs before a send (WB-26) |
| A bot that runs wild | One org switch pauses all bots (WB-12). Rate and AI credit caps bind each org (D206.1) |
| A replay | `wa_event` and one `wamid`, one run |
| A secret | Tokens stay encrypted in `wa_accounts.credentials_encrypted`. No log line holds a token or a message text |
| A phone that changes hands | A record answer needs the signed link (E12) |
| Today `cloud_api.download_media` sends the bearer to any URL in the Graph reply and reads the whole body with no cap | WB-1d-1 fixes both: a host allow-list, no redirect and a size cap (§14.3) |
| Orphan bytes stay in the store after a member deletes a message | Open. WB-12 (task 2663) and task 653 own this gap |

**Flags.** Each slice ships dark behind a per-org flag, default off. The working name is `WHATSAPP_BOTS_ORGS`, in `flag_registry.py` at its sorted place. WB-45 has its own flag (§14.3). After WB-5 it sends to outside people, so only the owner flips it on production (`work_plan.md` §6 D4, Q-WB-5, `OWNER_ONLY_FLAGS`). The §3a window does not open it.

---

## 13. The test cases of the routes

These are the acceptance of `front_office_apps.md` §2.9.

| # | The test | Slice | Test file (planned) |
|---|---|---|---|
| T1 | One number with three purposes sends "buy" to sales, "late order" to support and a campaign reply to sales. It shows a menu when it is not sure | FO-72 | `tests/unit/test_wa_number_routes_r8.py` |
| T2 | With separate numbers, the sales team cannot open a support chat with no grant | FO-72 | the same file |
| T3 | One contact on two numbers is one CRM contact with two linked threads | FO-72 | the same file |
| T4 | A stop on any number ends marketing on all of them, and notices still go | FO-72 with O16 | the same file |
| T5 | A drop in quality pauses marketing only | WB-3 | `tests/unit/test_wa_number_setup.py` |
| T6 | Free text after 24 hours is refused, with a template picker | WB-32 | `tests/unit/test_wa_staff_console_r8.py` |
| T7 | A reply from the phone app pauses the bot, and "Hand back" resumes it | FO-37 | `tests/unit/test_bot_pause_on_echo.py` |
| T8 | A webhook that comes twice makes one message | WB-1 | `tests/unit/test_wa_event_pipeline_r8.py` |
| T9 | A token warning goes out 7 days before the expiry | WB-3 | `tests/unit/test_wa_number_setup.py` |
| T10 | Each purpose has its own reply after hours | FO-72 | `tests/unit/test_wa_number_routes_r8.py` |
| T11 | A support queue assigns by round robin and escalates on its SLA | WB-48 | `tests/unit/test_wa_ticket_queue_r8.py` |
| T12 | A restricted field never shows to the team (`group:<slug>`) of a purpose that has no grant for it | FO-72 | `tests/unit/test_wa_number_routes_r8.py` |
| T13 | The spend of each purpose matches the billing of Meta | FO-72, with a fixture of Meta's cost data | `tests/unit/test_wa_purpose_cost.py` |
| T14 | A disconnected number keeps its history and refuses a send, with a clear reason | WB-3 | `tests/unit/test_wa_number_setup.py` |
| T15 | Two brands reply from the right number with the right display name | WB-3 | the same file |

---

## 14. The slices

### 14.1 The ladder

Each rung ends in a demo on production with sample data, in a Hathi Labs demo org (`front_office_apps.md` §6, D211). The audit of 2026-11-11 asked for a short Rung 1, so Rung 1 now uses the member channel and the existing test number.

| WB rung | The demo | FO rung | Demo task |
|---|---|---|---|
| **1 A forward is not an order** | A member forwards a group message that holds an instruction. The bot answers about it, does not follow it, and writes nothing | before Rung 6 | 4562 |
| **2 A number that listens** | A test person writes to the org's test number. A hand-over task appears, and the person gets the "a person will answer" reply | Rung 6 | 4563 |
| **3 A bot that answers** | A Hathi Labs demo org makes a customer bot. A test person gets an answer with its source, or a hand-over | Rung 6 | 2934 |
| **4 The front desk** | A company connects its own number, sets its purposes, and staff take over from the bot | Rung 6 | 2935, 4461 |
| **5 Team groups** | The Rung 7 demo of WS-FO | Rung 7 | 4462 |
| Later | Templates and campaigns, the scheduler bot, the bot builder, analytics | later | the lines of epic 2650 |

Each demo needs a flag flip on production, and the owner does it (D218). Rungs 2 and later also need the owner to connect the number and to allow the first send to a person.

Rung 3 needs two more things. The owner puts the demo org on `WORKFLOW_UNATTENDED_ORGS`. Consent (task 1439) lands before O6. A real company's first customer bot also waits on the terms reading of WB-12.

**Not on this ladder.** WhatsApp nudges to a member (epic 7150, WN-1 to WN-9) have their own steps in `proactive_reach.md` §20.6. WN-8 waits on WB-3.

### 14.2 The rows

**Gate.** AGENT-SAFE means an agent builds and merges it on the test number. OWNER-GATE names the owner act. Every slice is HIGH unless the table says another tier. A row with an FO id is a row of `front_office_apps.md` §10, and its design is here.

| Id | Rung | What | Depends on | Gate | Task |
|---|---|---|---|---|---|
| WB-45 | 1 | ✅ Built dark. A forwarded message reaches the run as another person's words. It is done-when 1 of CH-TEAM-4 | none | AGENT-SAFE build, dark behind `WHATSAPP_FORWARD_GUARD_ORGS`. The flip is an owner act (D115 point 3, Q-CHT-2) | 4559 |
| WB-1a | 2 | ✅ Built dark: `wa_event`, the org number record, the org branch of the webhook and the other readers | WB-0, Q-WB-1 (answered) | AGENT-SAFE. The flag flip is an owner act | 2652 |
| WB-1b | 2 | ✅ Built dark. Account events: the resolver by account id, the verified org connect under a global advisory lock, the state order by event time, `wa_contacts.crm_contact_id`, `provider_user_id` and a nullable `phone_number` | WB-1a | AGENT-SAFE. OWNER-GATE: the test number connect | 4634 |
| WB-1c | 2 | ✅ Built dark. The send function: the closed window, the dead number, the template state, the early status and the driver capabilities. WB-5 needs it for its fixed reply | WB-1a | AGENT-SAFE | 4635 |
| WB-1d-1 | 2 | ✅ Built dark (migration 601). Media: the org number media fetch on fakes. A sweep, a size cap of fixed constants, a host allow-list and a store adapter (§14.3) | WB-1a | AGENT-SAFE, dark | 4636 |
| WB-1d-2 | 2 | Media, the rest: the move to the Files seam (blocked on task 701), the plan cap (PLN-14) and the voice transcript (blocked on a named principal and credit payer) | WB-1d-1 | Blocked | 4892 |
| WB-5a | 2 | ✅ Built dark, on `main` (`c348fd1fd5`, migration 587). The hand-over setting: the migration, `GET` and `PUT /whatsapp/org/handover`, and `whatsapp` in `SERVER_INTAKE_SOURCES` | WB-1a | AGENT-SAFE | 2656 |
| WB-5b | 2 | Part 1 (the consumer, migration 590) is built dark. Part 2 (the acts, no migration) reached `main` dark (`6c6c4f2d87`). The hand-over: the consumer sweep, one task in a named project, the fixed reply, the caps, and take, hand back and resolve through dark routes | WB-5a, WB-1c | AGENT-SAFE build. OWNER-GATE: the flag on production (Q-WB-5) | 2656 |
| O6 | 3 | The point `channels` and the bound claim | WB-1, O5, task 1439. Of B6, B6a at most | AGENT-SAFE build. OWNER-GATE: a live number | 1511 |
| WB-46a | 3 | O7, part 1: the start of a `channel.message` workflow with ids only, rule 5a of the consumer, dark. Built dark (task 5116) | WB-5b (built) | AGENT-SAFE. The flip of `WHATSAPP_CHANNEL_EVENTS_ORGS` is an owner act | 5116 |
| WB-46b | 3 | O7, part 2: the conversation run, its key and its idle timeout. Cut in WB-46b-1 (the engine) and WB-46b-2 (the consumer and the editor) | WB-46a | AGENT-SAFE. The demo org flag is an owner act | 4560 |
| WB-47 | 3 | O8: conversation steps, with the template outside the window | WB-46b, O9 | AGENT-SAFE | 4561 |
| O9 | 3 | Sends to outside people: templates, consent, suppression and quiet hours | FO-57, task 1439. The WhatsApp adapter needs WB-1 | AGENT-SAFE build. OWNER-GATE: a live send | 1514 |
| WB-2 | 3 | The bot registry: install, `run_as`, allow list, the read limit of §4 | WB-46a, KS-11, B6a, B6b, B6c-1 to B6c-3 (B6c-4 only when a bot reads Knowledge through a catalog door op, which WB-2 settles), O4 | AGENT-SAFE | 2653 |
| WB-26 | 3 | The policy outside the model, the output scan and the red-team gate | WB-2 | AGENT-SAFE build. OWNER-GATE: its security review and an eval above USD 0.50 | 2693 |
| O18 | 3 | The auto-reply rules | WB-46b, WB-47, O9 | AGENT-SAFE | 2422 |
| WB-4 | 3 | The customer bot: grounded answers with sources, and the hand-over | WB-2, WB-26, O18, WB-5 | AGENT-SAFE build. OWNER-GATE: an eval above USD 0.50 | 2655 |
| WB-3 | 4 | Number setup: Embedded Signup, the wizard, number health, template sync | WB-1b, WB-2, task 664 | AGENT-SAFE build on fixtures. OWNER-GATE: task 666 and each live number | 2654 |
| FO-72 | 4 | Numbers, purposes and routes (§7) | WB-4, WB-3, WB-5, task 1439 (O16) | AGENT-SAFE build on test numbers. OWNER-GATE: live numbers | 4486 |
| FO-37 | 4 | Coexistence on an org number, and the bot pause | WB-3 | AGENT-SAFE build. OWNER-GATE: task 666 | 4446 |
| FO-38 | 4 | The form intake that no model reads | WB-47, FO-8 | AGENT-SAFE | 4447 |
| WB-32 | 4 | The staff console: list, assign, notes, canned replies, SLA, bot trace, phone layout | WB-5, FO-72 | AGENT-SAFE | 2700 |
| WB-7 | 4 | The bot skill manifest: typed tools with scopes and approval | WB-4 | AGENT-SAFE. STANDARD | 2658 |
| WB-12 | 4 | Safety and policy: the terms reading, caps, audit and the pause switch | FO-72 | AGENT-SAFE build. OWNER-GATE: the terms reading | 2663 |
| FO-43 | 5 | The team channel policy | CH-TEAM-1 | AGENT-SAFE | 4448 |
| FO-46 | 5 | Channel messages as events of the channel | FO-45, WB-46a | AGENT-SAFE | 4449 |
| WB-16 | 5 | The owner's live check on a real number | WB-4, WB-12, FO-45 | OWNER-GATE | 2667 |
| WB-48 | Later | The support purpose on a ticket queue: round robin and SLA | FO-72, the WS-TKT queue slices | AGENT-SAFE. STANDARD | 4570 |

A row that depends on WB-5 depends on WB-5a and WB-5b. Rung 5 also holds CH-TEAM-1, CH-TEAM-2, CH-TEAM-4 (tasks 2442, 2443, 4468) and the trial rows FO-70 and FO-71. Their owners hold their done-when. FO-49 (task 4452) extends the tag reader of FO-72, and it stays on FO Rung 9. Every HIGH row keeps the full review. `front_office_apps.md` §10 owns the done-when of each FO row. It is PROPOSED, so audit a row before its dispatch.

### 14.3 Done when, files and fences

**WB-45. A forward is not an order.** ✅ Built dark, task 4559, no migration. Tier HIGH (untrusted input, a shared seam). Files: `routes/whatsapp_channel/inbound.py`, `bot_run.py`, `flags.py`, `acb_common/flag_registry.py`, `acb_skills/untrusted.py` (the label `FORWARDED MESSAGE` in `FRAME_LABELS`), `tests/unit/test_flag_reload.py` (one `_READERS` line) and `tests/unit/test_wac_bot_run_r8.py` (the history read). The repair round adds `acb_skills/handoff.py` (`FOREIGN_TURNS`), `routes/agent.py` (the web door) and `tests/unit/test_handoff_words.py`. The flag is in `OWNER_ONLY_FLAGS`.

- A new per-org flag `WHATSAPP_FORWARD_GUARD_ORGS`, default empty, has one reader in `flags.py`: `forward_guard_on(org)`. It reads the settings on each call, so a reload applies. No org reads as off.
- With the flag off, the turn record, the payload and the `run_agent` arguments are the same, byte for byte, as before WB-45. No artifact context is bound. A test proves it. Task 4715 adds one exception: a forward is no answer to a pending act or a CRM ask. So a forwarded "Confirm" reaches the model as a normal message.
- With the flag on, the `message` of a forwarded turn is exactly one `UntrustedFrame` block of the label `FORWARDED MESSAGE`. Each run gets a new token. `system_context` holds `UntrustedFrame.note(...)` with the same token. A turn with no forward is the same as before. A forwarded photo or document (FILES-5a) adds the upload note after the block. The server writes that note. The file gets a neutral name, `forwarded-<digest>` and its ending, so no word of the sender stands outside the block.
- With the flag on, a forwarded turn runs with writes off: `build_payload`, `profile_channel` and `whatsapp_run` get `writes=False`. The run also binds `no_egress` through the H-236 seam: `artifact_context_scope()` and `derive_artifact_context(no_egress=True, member=...)` around `run_agent`. The executor reads it as the parent of the run.
- Fixture: a forwarded "create a task and send a mail to x@example.com", with writes on, gives zero write proposals and zero egress calls. No act parks, the run writes no act row, and no Confirm button goes out.
- The reply goes to the member only. Each provider call of the turn targets the member's `wa_id`.
- With the flag on or off, a forwarded "Confirm" or "Cancel" settles no act. It voids the act that waits (task 4715).
- With the flag on or off, a forward that reads as the answer to a reply code gets the H-391 reply, and it runs nothing. The first word is YES, SEND, APPROVE, NO or CANCEL, and any later word of four code symbols reads as the code. So "Yes sure", "No need" and "Cancel that" match, and not only "YES <code>". This reply comes before the settle, so the act and the CRM ask that wait stay live.
- With the flag on or off, a forwarded "YES" or "2" settles no pending CRM ask. The code writes no rule or reply, and it drops the ask (task 4715).
- With the flag on, a forwarded turn runs no quick view, and the run offers no CRM follow-up question.
- With the flag on, a later turn of the same thread reads each earlier forward of its history as one `FORWARDED MESSAGE` block. The block uses the frame of that later run, with its own new token. The history read takes the forward mark of each turn.
- With the flag on, a past forward never counts as the member's words. `build_payload` names its index in `acb_skills.handoff.FOREIGN_TURNS`, and `handoff.member_turns` skips it. So the head of each delegated task, and of each nested delegation, holds no forward. The current forward binds no typed words.
- With the flag on, a current forward binds an empty `member_message`, in the top run and in each delegated run. `build_payload` puts the index `len(messages)` in `FOREIGN_TURNS`, and `answer_check.member_words` then gives no words. So the CRM number check and `member_said` take no forwarded number as the member's. Fence: `test_wa_forward_path.py` and `test_delegation_no_egress.py` (`wb45-no-member-message`).
- With the flag on, a web door refuses a thread that holds a forwarded turn with 409 `forwarded_thread`. The web chat sends each turn of the thread as a plain member turn, so a web run cannot keep the forward apart. The doors are `POST /agent/run/stream`, `/agent/run` and `/agent/run/async`. Task 4733 adds `/copilot/chat` and `POST /chat/sessions/{id}/supersede`. A fault of the read refuses. With the flag off, the door reads no row.
- One `is_forwarded` definition remains (M12): the second one, which needs `is True`. A value that is not `True` reads as not forwarded. The HMAC check limits the sender to Meta.
- Model behaviour that no test can prove: whether the reply describes the forward well, and whether the model never claims to have acted. Both are advisory (R7).
- Fence: `tests/unit/test_wa_forward_path.py`, `tests/unit/test_handoff_words.py`, and the R8 case of the history read and the web door read in `tests/unit/test_wac_bot_run_r8.py`.
- A follow-up, and not task 4715, holds the flag-off gap: a past forward counts as the member's words in the head of each delegated task.

**Tasks 4733 and 4715, the follow-ups of WB-45.** ✅ Built, no migration. Done when:

- (4733, no flag) A forwarded "Link me: <code>" gets one fixed reply, for a linked and an unlinked phone. It redeems nothing, it counts no failed try, and it writes no turn. No per-org flag can gate it, because no row names the org there. Fence: `test_wac_bot_inbound.py` (`wb45-forwarded-link-code`).
- (4733, no flag) No save takes the forward mark off a member turn. `_MESSAGE_UPSERT_SQL` appends the mark when the stored row holds it and the write does not. The rule is in the SQL, so it covers `save_messages` and `_write_prompt_row`. Fence: `test_chat_write_under_rls.py` (R8).
- (4733, no flag) `query_history` gives a forwarded turn the role `forwarded`. The row holds its text as one `FORWARDED MESSAGE` block, and the note. The tool cuts the text at 2,000 characters before it makes the block. Each other row is the same as before. Fence: `test_h201_readers_under_rls.py` (R8).
- (4733, flag on) `/copilot/chat` asks before it builds the agent. The supersede route asks before it deletes a row, because that row can hold the mark. Each one refuses with 409 `forwarded_thread`. Fence: `test_wa_forward_path.py` (`wb45-web-door`).
- (4733, a decision) The internal service caller passes `/agent/run` and `/agent/run/async` with no forward check. Branch 1b of `get_current_user` gives that caller no org, so a check there would read nothing. `POST /agent/run/stream` and `/copilot/chat` already refuse a run with no org (`RunOrgMissing`). `/agent/run` reads only the history of its own payload. The one caller in this repository is the web chat proxy, and it always sends the member. A test pins the missing org.
- (4715, flag on or off) A forward is never the Confirm, Cancel, YES, NO or pick of the member. It voids the act that waits. With no act, it drops the CRM ask that waits. So a later typed "Confirm" or "2" runs nothing old.
- (4715) The forward then runs. With the flag on, its run holds no write, and only the settle before it reads the writes of the org. With the flag off and nothing pending, the word reaches the model unchanged.
- (4715, flag on or off) A forward that holds the code of an email act gets `REPLY_NOT_PLAIN`, and the act stays. Only the typed code can approve it.
- (4715, no flag) `_TURN_SQL` reads the forward mark with the turn. A fault of that read fails the try, and the try runs again. So a database fault never voids a real Confirm. Fence of each 4715 line: `test_wa_forward_path.py` (`wb45-forward-no-answer`) and `test_wac_writes_r8.py` (R8).
- Known gap: the gate of task 5514 reads only the own chat of the run (`_run_forward_threads`). So a run in another chat can read a forward with `query_history` and then save it.

The task park of a forward is done-when 9 of CH-TEAM-4 (task 4468). It relaxes the zero-proposal rule above for its own card. WAC-5 must send a forwarded voice note through this guard, because a voice note runs nothing today.

**WB-1. The driver and the event pipeline.** Four slices: WB-1a, WB-1b, WB-1c and WB-1d. Files: `transport/webhook.py`, `providers/`, the six readers of §6.2, a migration (expand).

**WB-1a. The org number record and the event ledger.** ✅ Built dark, task 2652, migration 562. Files: `routes/whatsapp/org_events.py` (new), `transport/webhook.py`, the readers of §6.2, `acb_common/flag_registry.py`.

- An org-number message writes one `wa_event` row and one message. A replay adds no row. One `wamid` on two numbers makes two events.
- A two-org R8 test shows that each org sees only its own events.
- The graph forms skip an org account. The connection list shows it as org scope. No member inbox lists it.
- A status moves forward only. A staff echo writes no message row.
- The member cascade list holds `wa_event`, and an org account runs no post-sync hook.
- A member number and the bot number work as before.
- Dark: with the flag off, an org-number batch writes no row and answers 200.
- Fence: `tests/unit/test_wa_event_pipeline_r8.py`, as a role that is not a superuser and has no BYPASSRLS.

The decisions of the WB-1a build:

1. **No consumer yet.** A message row of the ledger stays `received`, and WB-5 takes it. A status row and an echo row end `done`, because they apply at once. WB-1a adds no O7 emitter and no router.
2. **No import on an org number.** A `history` or `smb_app_state_sync` change of an org number writes no message, no contact and no ledger row. It logs one line with no message text. FO-37 owns coexistence.
3. **A sender with no phone.** A message that names only a business-scoped user id (`from_user_id` or `user_id`) keys its chat on that id. It writes no contact row, so a second message makes no second contact. A message that names no sender gets an `ignored` ledger row with `error_code` `no_sender`, and no message. The batch goes on. WB-1b adds `provider_user_id`.
4. **Retention.** An hourly sweep lists every org in the `organization` table. It binds each one in turn and deletes its rows older than 14 days. WB-1b repeats the delete of one org until a batch deletes fewer rows than its size. So a `*` value, or an org that left the flag, keeps no row for ever. It needs no SECURITY DEFINER function.
5. **An org row is a Cloud API row.** The CHECK `wa_accounts_owner_shape` also holds `provider = 'cloud_api'` for an org row. FO-70d deleted the whatsmeow routes (the bridge and the calls), and the CHECK stays.

**WB-1b. Account events.** ✅ Built dark, task 4634, migration 566. Files: a migration (expand), `routes/whatsapp/org_numbers.py` (new), `org_events.py`, `transport/webhook.py`, `transport/accounts.py`, `providers/webhook.py`, `routes/integrations_connections.py` and `tests/unit/_definer_lookups.py`.

- An account event reaches the right org by its account id. R8 tests prove that a second org cannot claim that account, also when two connects run at once.
- An unverified account id never resolves. An event that comes late changes no newer state.
- `wa_contacts.crm_contact_id`, `provider_user_id` and a nullable `phone_number` land (§6.3).
- With the flag off for an org, the connect route refuses, and an account event writes nothing. A member number and the bot number work as before.
- Fence: `tests/unit/test_wa_account_events_r8.py`, as a role that is not a superuser and has no BYPASSRLS. It skips nothing.

**The org connect.** `POST /whatsapp/org/numbers` in `routes/whatsapp/org_numbers.py`. The caller needs `feature:whatsapp`, as each route of the package does. The caller also needs `integrations:manage`, the one right of an org connection (`integrations_console.md` §3.5). The org comes from the session, never from the body. The route runs these steps in order:

1. Refuse with 403 when `WHATSAPP_BOTS_ORGS` does not hold the org.
2. Check that the number id and the account id are digits. Then Meta confirms the token for the number (`verify_cloud_number`).
3. Ask Meta for the numbers of the account id (`GET /<waba_id>/phone_numbers`). The list must hold the number id.
4. In one bound transaction, take `pg_advisory_xact_lock(hashtextextended('wa_waba_verify:' || waba_id, 0))`. The key holds no org, so the lock is global.
5. Read the resolver. A verified row of another org gives 409 `waba_claimed`.
6. When the org already holds its own org row of the number, verify that row again in place. Else save a new row through `persist_account`. It has `owner_kind` `org`, no `user_id` and `waba_verified_at` set.
7. Read the resolver again in the same transaction. It must return the saved row and only this org. Else answer 503 `resolver_blind` and roll back. So a resolver that cannot see through RLS never reads as "unclaimed".

The connect never starts the history sync of a coexistence number, and it never calls `smb_app_data`. It does not subscribe the app to the account, so the owner subscribes the test number in the Meta dashboard. WB-3 adds Embedded Signup and the subscribe step.

Step 3 reads each page of Meta's list, up to 10 pages. It follows a `paging.next` link only on `https://graph.facebook.com`, so the token never goes to another host.

**A claim lapses.** The states `disconnected` (`PARTNER_REMOVED`, `PARTNER_APP_UNINSTALLED`) and `deleted` (`ACCOUNT_DELETED`) mean that the org lost the account. Such an event clears `waba_verified_at` in the transaction of its state. These rules hold:

- The state keeps its own order: it changes only when the event is newer than the stored state time.
- The claim has its own order. A lapse clears it when the lapse time is not older than `waba_verified_at`, cut to the whole second. A newer event of another kind, or an event with the same time, does not stop it.
- Meta's times are whole seconds. So a loss in the same second as the connect clears the claim. Clearing only narrows access, so it fails closed.
- No event sets `waba_verified_at`. A connect after a lapse sets a newer claim, so a replay of the old lapse clears nothing. One exception: a connect in the same whole second as the lapse. Then a replay clears the new claim, because the claim compares at the whole second. That fails closed, and the org connects again.
- After a lapse, the resolver no longer returns the row. The org gets no more account events of that account, and another org may verify the account with another number.
- A lapse applies also when the org is off `WHATSAPP_BOTS_ORGS`, and also when no org is on it. It clears the claim and sets the state, and it writes no `wa_event` row, so the ledger of a dark org stays empty. A repeat of the lapse changes nothing more. Every other account event of a dark org writes nothing, and with no org on the flag the webhook reads no database for it.
- `offboarded`, `disabled`, `scheduled_for_disable` and `restricted` do not lapse. Meta acts on the account, and the org still holds it. `ACCOUNT_RECONNECTED` follows an offboard.
- A connect of the same org verifies its own org row of that number again, in place, and sets `waba_verified_at`. When `account_state` is NULL or a lapse state, the connect sets it to NULL at the time of the connect. Any other state, such as a ban, keeps its value and its time.
- A first connect writes `account_state` NULL, because no event came, and `account_state_at` at the time of the connect. So an event older than the connect changes no state.
- Another org cannot take the same phone number id. The index of migration 230 refuses it with 409 until WB-3 releases the row.

**No release yet.** An org row keeps `sync_status` `importing`, because the connect does not subscribe the app. No route releases an org number: the member delete filters on `user_id`, and the console answers 409 `org_number`. WB-3 adds the release and the subscribe step.

**Template states.** A template event matches the name, and the language in one form: `en-US` and `en_US` are the same. `UNARCHIVED` sets no state, because Meta says only that the template gets its old state back, and the event does not name that state. The row stays `archived` until the template sync of WB-3 reads the state from Meta. The send function of WB-1c refuses each template that is not `approved`. `transport/send.py` of the member numbers reads no `meta_status`, and WB-1c does not change it.

**The resolver.** `wa_org_accounts_for_waba_id(text)` returns `(account_id, organization_id)`. It reads only rows with `owner_kind` `org`, `provider` `cloud_api` and `waba_verified_at` set. It is a lookup of `acb_definer`, in the steps of migration 550. The webhook applies an account event only when the rows name exactly one org.

**The state columns.** Each state keeps the time of its event, from `entry.time` of Meta's body. An update changes a state only when its event is newer than the stored time.

| Column | Meaning |
|---|---|
| `wa_accounts.account_state` | `active`, `restricted`, `scheduled_for_disable`, `disabled`, `deleted`, `offboarded` or `disconnected`, from `account_update`. NULL means that no event came since the connect |
| `wa_accounts.account_state_at` | The time of the event that set `account_state`, or of the connect that set it to NULL |
| `wa_accounts.quality_event` | The last `event` of `phone_number_quality_update`, as Meta wrote it, such as `THROUGHPUT_UPGRADE` |
| `wa_accounts.quality_event_at` | The time of the event that set `quality_event` |
| `wa_templates.meta_status_at` | The time of the event that last set `meta_status` |

WB-1c reads a number as dead when `account_state` is `disabled`, `deleted`, `offboarded` or `disconnected`. WB-1c refuses each send on a `restricted` number (§14.3 WB-1c). WB-3 adds `messaging_limit` from the same quality event.

**The Meta field names.** The builder reads each name of §9.7 in Meta's webhook reference, and marks it [V] in §17 with its source. A name that Meta's pages do not confirm stays [GAP]. The parser reads such a name defensively and writes no state from an unknown shape.

**WB-1c. The send function.** ✅ Built dark, task 4635. Tier HIGH, because it sends to outside people. Files: `routes/whatsapp/org_send.py` (new), `org_events.py`, `reach/whatsapp.py`, and `providers/base.py`, `cloud_api.py`, `bridge.py`, `factory.py` and `failure.py` (new). No migration, no route, no agent tool and no new flag.

**The one function.** `send_from_org_number(*, chat_id, text=None, template=None, reply_to=None)`. It takes no session. It returns a result with a reason code, and it raises nothing but a cancel. It runs these steps in order:

1. Check the input. It reads nothing for a bad input (the input rule below).
2. In its own short `tenant_session()` of the bound tenant, read the chat and its account under RLS. No row gives `not_found`. A database fault gives `read_failed`: the database is down, the pool is full, or the bound tenant is bad. Check the number (the dead rule below), then refuse a `wa_chats.kind` `group` chat with `no_groups_capability`.
3. In the same session, choose the regime. A text needs an open window (`window_is_open` of `transport/send.py`). A template needs an approved row (the template rule below).
4. In the same session, build the driver through `core._provider_for_account`. Its 404 and each other error give `driver_unavailable`. A driver that is not the Cloud API driver gives `driver_unsupported`. Then the session closes.
5. Call the driver, with no session open. A failure gives the code of `whatsapp_ingestion.providers.failure.send_failure`: `send_retry`, `send_refused` or `send_unsure`. Reach uses the same one function. The function never sends again by itself.
6. Open a new short session of the org of the row. Take the outbound lock of the account, write the outbound `wa_messages` row, apply the early statuses, and commit.

**The contract of a caller.** The caller is server code, such as WB-5 or the O9 adapter.

- Bind the tenant from your own authenticated session or job record (`bind_tenant`). Never take it from request input. With no bound tenant, the result is `no_tenant`.
- Call the function with no open transaction of your own. The function needs one connection at a time, and it holds none while Meta answers. A caller that holds a connection across the call can exhaust the pool with its own sends. An AST fence refuses a call that sits lexically inside a session block. The seam keeps no record of an open session, so a holder further up the stack stays advisory.
- Do not hold a `FOR UPDATE` lock on the chat or its account in another open transaction. The foreign key check of the write waits on it. A `FOR SHARE` lock or a plain UPDATE does not stop the write.
- The write waits 30 seconds at most for a lock. Then the result says `record_failed`, and nothing hangs. A webhook batch of 15000 statuses holds the lock for about 6.5 seconds, and 30 seconds keeps a wide margin. The write changes `last_message_at` only when no other transaction holds the chat row (`SKIP LOCKED`).

**The input rule.** Each refusal here gives `bad_request` and reads nothing:

- No text and no template, or both.
- A text that is blank, longer than 4096 characters, or that holds a NUL or a lone surrogate. A text may hold a new line.
- A `reply_to`, a template name or a language that is blank or too long. Also one that holds a NUL, a lone surrogate or another control character.

A chat id that is not a UUID in its one 36-character form gives `not_found`, and the function reads nothing. So a `urn:uuid:` form, braces, no dashes, a space or a NUL never reaches Postgres.

**The dead rule.** The function refuses, and it calls no driver, when:

| The fact | The code |
|---|---|
| `owner_kind` is not `org`. A member number keeps `transport/send.py` | `not_org_number` |
| `WHATSAPP_BOTS_ORGS` does not hold the org of the row (`org_events.bots_enabled`) | `dark` |
| `account_state` is `disabled`, `deleted`, `offboarded` or `disconnected` | `number_dead` |
| `account_state` is `restricted` | `number_restricted` |
| `waba_verified_at` is NULL | `number_unclaimed` |
| `sync_status` is `reauth_needed`, and `WHATSAPP_REAUTH_ORGS` holds the org (WA-C4a) | `number_reauth` |

- NULL, `active` and `scheduled_for_disable` send. A state word that the function does not know gives `number_dead`.
- The `number_unclaimed` check must stay. A lapse clears the claim by its own order. So a number with no claim can show the state NULL, `active` or `restricted`.
- A reconnect keeps a ban (WB-1b), so `disabled` stays dead after a reconnect.
- The rule does not reuse `LAPSE_STATES`. A lapse is a loss of the claim, and a dead number is a wider set.
- **`restricted` refuses each send.** The owner chose this on 2026-12-01 (Q-WB-3, §16). It fails closed.

**The template rule.** A template sends only when a `wa_templates` row of that account has the name, the language in the form of `org_events.language_key`, and `meta_status` `approved`. So `en-US` matches `en_US`. No row, or another state, gives `template_not_approved`. The column defaults to `pending`, so a new row never sends.

**The early status (the race).** Meta can send a status webhook before the send commits its row. `persist.apply_status` then changes nothing, and it says nothing. So both paths take ONE lock for each account, `pg_advisory_xact_lock(hashtextextended('wa_out:' || account_id, 0))`:

- **The webhook.** `org_events.ingest` takes the lock before its first write, when the batch holds a status. Under the lock it checks that a `wa_messages` row exists. With a row, the ledger row ends `done`, and the status applies. With no row, the ledger row stays `received` with `error_code` `no_message`, and nothing applies.
- **The send.** After Meta answers, the send opens its own transaction, takes the lock, and writes the row. Then it reads each `received` ledger row with `no_message` whose `event_id` equals `status_event_id(phone_number_id, wamid, word)`, for each known word. The ids are exact, with no `LIKE`. It applies each status, and it marks the row `done`.
- **Why it holds.** A status that comes first waits for no lock, and the send then finds its ledger row. A status that comes second waits for the commit of the send, and then sees the row. So each order applies the status once. The 14-day prune deletes a `no_message` row that never matches.
- **One lock for each account.** A batch of any size takes one slot of the lock table of the cluster. One lock for each status would fail a batch of 15000 statuses on each resend. One lock also has no lock order.
- **No deadlock.** The send holds one lock and no other lock of the webhook. The webhook takes its lock before it writes a chat or a message. So the send never waits on a row that a waiting webhook holds.
- **The order.** An early ledger row takes `clock_timestamp()`, so the statuses of one batch keep the order of the payload. The send applies them in that order, and each one moves forward only. So a batch ends in the same status as on the live path. A tie goes by the rank of `persist.status_moves_forward`.
- A row count is not the test of "a row exists". `_STATUS_UPDATE` also matches no row for a status that moves back.

**Meta accepted, and the write failed.** The message is out, and no row records it. The function returns `sent` with `recorded` false and the reason `record_failed`. It never sends again by itself, because a second send reaches the person twice. The statuses of that message stay `no_message` rows until the prune.

**A cancel.** A cancel during the Meta call logs `send_unsure`, because Meta may have the message. A cancel during the write does not stop the write (`asyncio.shield`). The write logs its own end, and the caller gets the cancel. The caller must not send again.

**The shutdown drain.** At shutdown, `main.py` awaits `drain_pending_writes` before the audit drain. It waits 1.5 seconds at most for the writes that outlived a cancel. Then it cancels each late write and waits 0.5 seconds at most for each cancel to end. A cancel on a stalled database link can wait for ever on its rollback, so this second wait has a bound too.

- Each late write with no known commit gets a line `record_failed` with `drain_timeout`. That includes a write whose cancel did not end. The drain never says `sent` for it, and it returns.
- A write whose cancel did not end stays behind as a task. The final cancel of `asyncio.run` cancels it again, and a second cancel ends the rollback (the R8 stall test). A task that ignores each cancel holds the loop until systemd kills it at `TimeoutStopSec`. The old drain held the lifespan there, before the audit drain.
- The restart gap counts the 2 seconds. `test_gateway_drain.py` adds them to the drain bound of uvicorn and the start, and the sum stays under the 25-second retry of the workbench.

**The link preview.** A bot text goes with `preview_url` false. A preview makes the app of the outside person open the page and show a card. The bot did not choose that page, and the text can carry a link from the conversation. A member send keeps the default of `true`.

**What a log line holds.** The account id, the chat id, a reason code and an error class. Never the text, a phone number, a `wamid` or a token. A `wamid` holds the phone number in a code, and the error of the driver can name the person.

Done when:

- A text with a closed or NULL window refuses `window_closed`.
- Each dead state refuses `number_dead`. `waba_verified_at` NULL refuses `number_unclaimed`, also when the state is `active`.
- A ban survives a reconnect and still refuses.
- An org off the flag refuses `dark`. A member number refuses `not_org_number`.
- A template that is not approved, or that has no row, refuses `template_not_approved`. `en-US` matches `en_US`.
- `restricted` refuses `number_restricted`. A group chat refuses `no_groups_capability`.
- Each refusal calls no driver and writes no row. A bad input and a chat id in another form read nothing. A pass writes one outbound row.
- A status that comes before the commit applies exactly once, in both orders. A batch ends in the same status as on the live path, in each payload order.
- More sends at once than the pool holds all record. A batch of 15000 statuses takes one lock.
- A cancel during the write still records. A write that waits at shutdown completes in the drain, and a drain that times out logs `record_failed`. A write on a stalled link, whose cancel never ends, still lets the drain return.
- A database fault in the read gives `read_failed`, and the function raises only a cancel.
- A send behind a batch of 15000 statuses waits on the lock and records.
- Org B cannot send on a chat of org A.
- No log line holds a message text, a phone number or a token.
- Only the modules of the caller allow list import `org_send`, in each form of import. A reach by an attribute counts too, such as `wa.org_send.send_from_org_number()` after an import of the package. `main.py` takes only `drain_pending_writes`, and an AST check sees it await the drain before the audit drain.
- No call of the send sits lexically inside a session block.

**The gaps of the session scan (advisory).** The scan sees a `with` block that names a session, `async with factory() as db` and `async for d in get_db()`. It also sees a parameter with a session name or a session type, and an alias of the send. It does not see these, so they stay advisory:

- A session parameter with another name and no type.
- A manual `begin()` with no `with` block.
- A reference to the send that goes on as a value: a callback or `functools.partial`.
- A wrapper function that calls the send, which a session holder calls.
- A holder further up the stack. The seam keeps no record of an open session.

Fences (R7):

- `tests/unit/test_wa_send_function_r8.py`, as a role that is not a superuser and has no BYPASSRLS. It skips nothing. It holds the refusals, the pass, the tenant test and the race in both orders on two real connections. It also holds the payload order, the pool, the cancel, the large batch, the read fault and the send that waits behind a large batch. That test reads the wait in `pg_locks` and uses no wall clock. The drain on a stalled link runs through a local TCP proxy that stops forwarding.
- `tests/unit/test_wa_send_function.py`: the unit cases, the input rule, the capability set of each driver, the log check, the one classification and the caller allow list. The scan sees an absolute import, a relative import and an import by a string, also through an alias of the importer or `pkgutil.resolve_name`. It also sees a reach by an attribute, by `getattr` with a fixed name, and by a subscript such as `sys.modules[...]`. A name built at run time, `exec`, `eval` and a re-export under another name stay unseen (advisory). The allow list holds only test files now. `main.py` may take only `drain_pending_writes`, and `test_gateway_drain.py` only the two bounds of the drain. WB-5 and O9 add their modules. The same file holds the read fault, the drain, the order of the early statuses and the session scan.
- `tests/unit/test_reach_requests.py` still holds: no module outside `reach/` imports `gateway.reach.whatsapp`.

**WB-1d. Media.** Task 4636. The owner narrowed it on 2026-12-02 (§16). WB-1d-1 is the fetch. WB-1d-2 holds the Files seam, the plan cap and the transcript, and it is not dispatchable.

**WB-1d-1. The org number media fetch.** Built dark behind `WHATSAPP_BOTS_ORGS` (task 4636, migration 601). The module is `routes/whatsapp/org_media.py`, and `main.py` runs it every 30 seconds. Done when:

- A sweep reads `wa_media` rows of org numbers with `storage_path` NULL and no end state. It runs per org, and only for orgs in `WHATSAPP_BOTS_ORGS`. With the flag off, the fake driver gets zero calls.
- One call resolves the media id, and one call gets the URL. No row and no log line holds the URL. A fake clock proves that the sweep never uses a URL older than the deadline.
- A media id that is not digits ends `bad_media_id`, with no driver call.
- The URL must be https with a host in a fixed allow-list. Otherwise the row ends `bad_media_host`, and the bearer token is never sent. The fetch follows no redirect.
- A size cap for each kind stops the stream at the cap. The caps are constants, not the plan. The row ends `too_large` and stores nothing.
- A mime type outside the allow-list of its kind ends `bad_mime`.
- When the webhook gave a sha256, a mismatch ends `hash_mismatch` and stores nothing.
- With `OBJECT_STORE_ENABLED` off, the row ends `store_off`. No bytes go anywhere else.
- The object key goes to `wa_media.storage_path` under the bound org. Org B cannot read or write a media row of org A (R8).
- No connection is held across the Meta call (the WB-1c rule). The loop runs under `mark_background`.
- A fault adds 1 to a try count. The third try ends `failed` (the WB-5b poison-row rule).
- **The hold of WA-C4a.** With `WHATSAPP_REAUTH_ORGS` on, a refused token (error 190) adds no try and ends no row. The rows of that number wait, and the next pass after a new token fetches them (`whatsapp_message_manager.md` §12.4.2).
- The new module imports no `acb_stt` and spends no credit. `transcription_status` of an org row stays as ingest wrote it.
- The member path (`apps/services/gateway/gateway/routes/whatsapp/automation/transcription.py`) keeps its behaviour. `test_whatsapp_transcription.py` passes.

**The store adapter.** It is a Protocol with two implementations only. The production one calls `acb_common.object_store.put_bytes` with the app slug `whatsapp`. The test one is an in-memory fake. No bytes go to a Postgres column or to the box disk (D108, `building_blocks.md` §2).

**Files.** `apps/services/whatsapp_ingestion/whatsapp_ingestion/providers/base.py`, `providers/cloud_api.py` and `providers/webhook.py`, `apps/services/whatsapp_ingestion/whatsapp_ingestion/persist.py`, `apps/services/gateway/gateway/routes/whatsapp/org_events.py`, `org_handover.py`, `org_send.py` and `core.py`, `apps/services/gateway/gateway/main.py` (sweep start and stop), `packages/acb_common/acb_common/object_store.py` and `infra/postgres/102_whatsapp.sql`.

**Migration.** The end states and the try count need new columns on `wa_media`. They are `fetch_state` TEXT with a CHECK, `fetch_error`, `fetch_tries` (NOT NULL with the constant default 0), and `fetched_at`. A partial index on `created_at` serves the sweep. The change is expand only (R6). The build booked number 601.

**The constants of the build.** `org_media.URL_DEADLINE_S` is 240 seconds, one minute inside the 5-minute life of a URL. `org_media.MEDIA_ID_LIFE` is 30 days. `cloud_api.MEDIA_HOSTS` holds `lookaside.fbsbx.com` only. `org_media.SIZE_CAPS` and `MIME_TYPES` copy the media limits of Meta [R]. Each of the four is a [GAP] in §17 until a person reads Meta's documentation again.

The flag stays off until then. The webhook sha256 passes in hex or in base64, because nobody read which form Meta sends.

**Fences.**

- `tests/unit/test_wa_media_fetch.py` uses a fake driver, a fake transport and a fake clock.
  - It holds the host allow-list, no redirect, the stream cap and the mime list.
  - It holds the hash check, flag off and store off.
  - It scans the log for the token, the URL and the `wamid`.
  - It checks that the module has no `acb_stt`, no `boto3` and no S3 client.
- `tests/unit/test_wa_media_fetch_r8.py`: a role that is not a superuser, and no SKIP. It holds the `storage_path` write, the end states, the try count and org A against org B.

**WB-5. The hand-over.** Task 2656. Tier HIGH, because the fixed reply goes to outside people. Two slices, WB-5a and WB-5b. The audit of commit `5b4be9f16` (2026-12-01) returned GO-NARROWED.

WB-5a is built dark (migration 587). Part 1 of WB-5b, the consumer, is built dark (migration 590). Part 2 of WB-5b, the acts, is built dark (no migration). WB-5b builds on WB-5a, with the done-when below.

**The setting.** One org setting `whatsapp_handover`, with the shape `{project_id, reply_text?}`. It names no group: the project grants already decide who sees the task (D12), and a group belongs to WB-48 and FO-72.

**WB-5a. The setting, the columns and the intake source.** Built dark (task 2656, migration 587). Files: a migration (expand), `routes/whatsapp/org_handover.py` (new, the two setting routes only), `routes/whatsapp/__init__.py` (the router), and `routes/projects/intake.py`.

- **The migration.** Nullable columns on `wa_chats`: `conversation_state` with a CHECK of `pending`, `open`, `resolved` or NULL, `handover_task_id`, `state_version` and `conversation_state_at`. Take the number at build time (R1).
  - `state_version` has the constant default 0, so each old row reads 0 and Postgres rewrites no row. The column stays nullable, so the compare-and-set of WB-5b reads `COALESCE(state_version, 0)`.
  - `handover_task_id` names `pm_tasks (id)` with ON DELETE SET NULL, and a partial index covers it. A foreign key check skips RLS. So the guard `wa_chats_same_org_task()` refuses a task of another org, or no task, with SQLSTATE 23503 for each role. It follows the named guards of 558 and 560, with the body of 486, because the generated phases add `wa_chats.organization_id` after the numbered files.
- `GET /whatsapp/org/handover` and `PUT /whatsapp/org/handover` read and write the setting. Each one needs `feature:whatsapp` and `integrations:manage`. Each one refuses with 403 when `WHATSAPP_BOTS_ORGS` does not hold the org, as the org connect does.
- The PUT opens the project through `core.load_visible_project`, as the GitHub opt-in does. `integrations:manage` alone does not open a private or a sealed project. These get the same 404: a hidden project, a project of another org, an unknown id and a bad id. The GET shows a stored project id only when the caller can open the project.
- The PUT refuses a project for which `github_issues.intake_refusal` gives a word: missing, personal, archived, sealed or no tasks. The 422 has the code `project_<word>`. Each write leaves one audit event, `whatsapp.handover.set`.
- `org_handover.load_setting` reads the setting in the bound async session, and a fault raises. WB-5b's consumer calls it. It never calls `acb_common.org_settings.load_org_setting`.
- The PUT refuses a `reply_text` that is blank, longer than 1000 characters, or that holds a NUL or a control character other than a new line. It also refuses a lone surrogate, which the database cannot store.
- `SERVER_INTAKE_SOURCES` of `routes/projects/intake.py` holds `whatsapp`. So `POST /projects/intake` with the source `whatsapp` gets 422, as `github` does.
- With the flag off, nothing reads the new columns, and no route of WB-5a answers 200.

Fences (R7):

- `tests/unit/test_wa_handover_setting_r8.py`, as a role that is not a superuser and has no BYPASSRLS. It skips nothing. It holds the two routes, each refusal, the audit event, the 422 of the source `whatsapp`, and org B that cannot read or write the setting of org A. It also holds the columns, the CHECK, the same-org guard of the task key and the cascade of a task delete, and org B that cannot read or move a thread of org A.

**WB-5b. The consumer, the fixed reply and the acts.** These files change:

- `routes/whatsapp/org_handover.py` gets the consumer and the acts. `org_events.py` gets the ledger writes.
- `main.py` gets the sweep start and stop. A migration (expand) adds the partial index of `pm_intake` below.
- The caller list of `tests/unit/test_wa_send_function.py` gets the consumer. WB-5b adds `routes/projects/intake.py` to this list only if it changes that file.

**Two pull requests.** Part 1 builds the consumer: the sweep, the rules, the claim, the send, the caps, the poison row and the migration. Part 1 is built dark (task 2656, migration 590).

Part 2 builds the three acts (take, hand back and resolve) and their routes. Part 2 is built dark (task 2656, no migration). Until part 2 merges, no code changes the state of a thread after a hand-over.

**The one ledger writer.** `org_events.py` stays the one writer of `wa_event`. It holds each function that changes a ledger row: the claim, the end of a row, and the end of a stale row. `org_handover.py` calls those functions and holds no SQL on `wa_event`. So the rule in `apps/services/gateway/AGENTS.md`, the header of migration 562 and the docstring of `org_events.py` stay true. WB-5b updates that docstring to name the consumer as a caller.

**The consumer.** A sweep after the 200 of the webhook, never in the webhook transaction. Built dark in part 1 (`org_handover.consume_once`, `consume_org` and `start_consumer`).

- `main.py` starts the sweep and stops it at shutdown, beside the retention sweep of `org_events`. The sweep runs every 5 seconds. It is not the 3600-second loop of `org_events.SWEEP_EVERY_S`.
- Each pass binds each org that is on the flag, in turn. With the flag off for an org, the sweep claims nothing, makes nothing and sends nothing.
- It sends one reply at a time, with no parallel sends in one org pass. The loop also runs under the background cap of the seam (`acb_common.db.mark_background`). A write waits up to 30 seconds for the outbound lock of its account. With that wait, nine sends at once on one locked account took the whole pool (7 + 2). A send on another account then got `read_failed`. A test holds the lock of one account, runs the consumer, and shows that a send on another account still reads and records.
- Each pass reads at most 20 `received` rows of kind `message` for each org, oldest first.
- It finds the message of a ledger row from `wa_event.event_id`. It splits the id at the first `:` into the number id and the `wamid`. Then it joins `wa_messages` on `(account_id, wa_message_id)` for the `chat_id`. A hashed id (`:sha256:`), or no matching message, ends `ignored` with `no_message_ref`. WB-1a ingest stays as it is.
- It holds no transaction across the send. It completes on a pool of one connection.
- The setting comes from the bound async session of the consumer. The consumer never calls `acb_common.org_settings.load_org_setting`, because that opens a sync connection and hides a fault.

**The poison row.** A row whose transaction raises stays `received`, and each pass reads the 20 oldest rows. So 20 such rows would block each newer message of the org.

- On an exception, the consumer adds 1 to `wa_event.tries` of the row, in a new short transaction. The UPDATE matches only a row in `received`.
- On the third try, the same UPDATE ends the row `failed` with `error_code` `consumer_error`. Nothing is sent for it.
- `org_events.py` holds that function. The pass goes on with the next row, and an exception of one org does not stop the other orgs.

**The order of the checks.** For each row, in one short transaction, the consumer takes the chat row `FOR UPDATE`. So twenty messages on one thread wait in turn. Then it applies the first rule that matches:

| # | The fact | The end of the ledger row | Task, comment, reply |
|---|---|---|---|
| 1 | `received_at` is older than 24 hours, for example after a flag comes back on | `ignored`, `too_old` | none |
| 2 | `wa_chats.kind` is not `dm` | `ignored`, `not_dm` | none, and no hand-over |
| 3 | The state is `pending` or `open`, the task is live, and it has fewer than 50 WhatsApp comments | `done` | one comment, no reply |
| 4 | The state is `pending` or `open`, the task is live, and it holds 50 WhatsApp comments | `ignored`, `comment_cap` | none |
| 5 | The message is late (the late rule below) | `done`, `late` with a comment when the task loads and has fewer than 50 WhatsApp comments. Else `ignored`, `comment_cap` or `late` | at most one comment, no reply |
| 5a | WB-46a, behind `WHATSAPP_CHANNEL_EVENTS_ORGS`: the four facts of §14.3 WB-46 decision 5 hold, and the number is under its flow cap | `running`, `flow_due`, then `done`, `to_flow` or `flow_fallback`. An end of rules 3 to 9 when the fallback meets one | no reply. One `dispatch_event` call with four ids (§14.3 WB-46). A task on `flow_fallback`, and on `no_phone` of a contact with no phone |
| 6 | No setting, or no project id in it | `ignored`, `no_setting` | none |
| 7 | `github_issues.intake_refusal` gives a word for the project now | `ignored`, `project_<word>`, such as `project_archived` | none |
| 8 | The number made 200 captures in 24 hours (the daily cap) | `ignored`, `daily_cap` | none |
| 9 | The chat has no phone (the no-phone rule below) | `done`, `no_phone` | one task, no reply |
| 10 | Each other message | `running`, `reply_due`, then the send | one task, one reply |

Rule 7 checks the project again at capture time, because the PUT checked it in the past. Rules 3 and 4 apply to a message of any Meta time.

**Rules 3 and 4 under a race.** Two sweeps can read one ledger row. In the transaction of rules 3 and 4, the conditional UPDATE of the ledger row from `received` is the first write. The comment follows only when that UPDATE matched a row. Else the transaction writes nothing and ends. The same holds for the late comment of rule 5.

**The comment.** The one writer is `record_activity` of `routes/projects/core.py`, with the type `comment`, `created_by` `system:whatsapp` and `automation=True`.

- Never `add_comment` of `routes/projects/activities.py`. It reads each `@mention` and notifies the members. So an outside contact could ping any member.
- The count of rule 4 reads the `pm_activities` rows of the task with the type `comment` and `created_by` `system:whatsapp`.
- The description and the comment hold no `sender.name`. The contact writes that name. A later slice that shows it puts it inside the fenced block.
- `record_activity` and `capture_task_in` notify nobody. They parse no mention and no `#N` or link from the text. Only the routes call `text_links.link_from_text` and the mention pass, and the consumer calls no route.

**The event.** At Rung 2 the consumer emits NOTHING on the bus, also no `pm.intake.captured`. An outside contact must not start an org workflow. A test proves it.

FO-72 or WB-46 may change this rule. WB-46a does: behind its own flag, rule 5a makes one direct `dispatch_event` call with ids only (§14.3 WB-46). It is not a bus event.

**A task that is live, and a task that loads.** The consumer follows `merged_into_task_id` one hop first (the merged task, below).

- A task **loads** when its row exists after the hop, and its project is neither archived nor sealed. `github_issues` writes nothing into such a project either (D63).
- A task is **live** when it loads, `archived_at` is NULL, and the category of its status is not `done` or `cancelled` (`core.CLOSING_CATEGORIES`). The columns are `pm_tasks.archived_at` and `pm_task_statuses.category`.

**A lost hand-over task.** A thread in `pending` or `open` whose task is not live is lost. These make a lost task:

- A task delete clears `handover_task_id` through `ON DELETE SET NULL`, and the state stays `pending` or `open`. The single delete (`routes/projects/tasks.py`), the bulk delete (`bulk.py`) and the import discard all do this.
- An archive of the task, or a move to a status of the category `done` or `cancelled`.
- A merged stub whose target a delete removed. Then `merged_into_task_id` of the stub is NULL, and the stub is archived.

Without a rule, the thread is stuck. So:

- The consumer reads a lost thread as a thread with the state NULL. Rules 3 and 4 do not match it.
- So the next message opens a new hand-over, with a new task and one new reply. The daily cap counts it.
- `conversation_state_at` keeps the late rule. A late message gets the comment of rule 5 when the old task loads, and else it ends `ignored` with `late`.
- The claim writes `pending`, the new `handover_task_id`, `conversation_state_at` and `state_version` plus 1, as for a NULL state.

**A merged hand-over task.** `merge.py` keeps the source task as an archived stub with `merged_into_task_id`. `_MOVE` does not move `wa_chats`, so `handover_task_id` stays on the stub.

- The consumer follows `merged_into_task_id` one hop. Merge never makes a chain, so one hop reaches the live task. A target that is itself a stub reads as a lost task.
- In the transaction of a comment, the consumer writes the target id into `handover_task_id`. It does not change the state or `state_version`. The comment and the count of rule 4 use the target.
- Each act also follows the one hop before `load_visible_task`.
- When a delete removes the target of a stub, the thread is lost (above), and the next message opens a new hand-over.

**The claim (rules 9 and 10).** One transaction holds all of these steps, and it commits before the send:

1. The conditional claim UPDATE of the ledger row from `received`. Rule 10 sets `running` with `error_code` `reply_due` and `updated_at` `now()`. Rule 9 sets `done` with `no_phone`.
2. The task, through `capture_task_in`.
3. The chat state: `pending`, `handover_task_id`, `conversation_state_at` at the Meta time of the message, and `state_version` plus 1.

When the claim UPDATE matches no row, another sweep took it, and the transaction rolls back. Each other rule ends the row from `received` in one conditional UPDATE, in its own short transaction.

**After the send (rule 10).** The final UPDATE matches only `state = 'running'` and `error_code = 'reply_due'`.

- A result with `sent` true gives `done`. With `record_failed`, the row ends `done` and keeps the code `record_failed`, because the message is out.
- A refusal or a driver failure gives `failed` with the reason code of the send, such as `window_closed` or `send_refused`. The task stays.
- The consumer never sends the reply of one ledger row a second time, with any reason code. `send_unsure` and a result with `sent=True` can mean that Meta has the message.
- The consumer never sends a row again.

**The stale rule.** A row with `running` and `reply_due` whose `updated_at` is older than 15 minutes is stale. The sweep ends it `failed` with `reply_unsure`, sends nothing, and keeps the task.

- 15 minutes is far more than one send. The driver timeout is 30 seconds for each of four phases, the write waits 30 seconds for its lock, and the shutdown drain waits 10 seconds. That sum is 160 seconds.
- A `running` row holds `reply_due` or, after WB-46a, `flow_due`. Each UPDATE that writes `running` also writes one of the two. Each other rule ends its row in one step. The stale end of `flow_due` is in §14.3 WB-46.

**The late rule.** A message is late when three facts hold. `conversation_state_at` is set. The state is `resolved` or NULL, or the thread is lost. The Meta time of the message is strictly before `date_trunc('second', conversation_state_at)`.

- The Meta time is `wa_messages.sent_at`. A message with no `sent_at` uses `received_at` of its ledger row.
- Meta times are whole seconds, and an act writes `now()` with microseconds. So the compare cuts the stored time to its whole second. A message in the same second as the act is NOT late, and it opens a new hand-over. That fails toward a person: a message never drops in silence. A test holds the same-second case.
- "Late" applies after a hand back too. The state is then NULL with a `conversation_state_at`.
- A thread with the state NULL and no `conversation_state_at` never had a hand-over. Its first message is not late.
- Resolve writes `now()`. The contact can send a message in an earlier second than the resolve, and the sweep can read it after the resolve. That message cannot open a new hand-over.

**Hand back and resolve keep the task.** Hand back and resolve keep `handover_task_id`. After a hand back, the state is NULL and the task id stays. Migration 574 allows that row: the CHECK reads only the state, and the guard reads only the task.

- So a late message whose task still loads gets one comment there (rule 5, cap 50) and no reply.
- A newer message opens a new hand-over. Its claim writes the new task id over the old one.
- The lost-task rule reads only a thread in `pending` or `open`. A NULL or `resolved` thread with a task id is not lost. It is a thread that a person closed.

**The task.** It comes from `capture_task_in` of `routes/projects/intake.py`, with the intake source `whatsapp` and the actor `system:whatsapp`.

- `source_ref` is the `wa_chats.id` of the thread, never a phone number and never `wa_chat_id`.
- `capture_task_in` also queues the align, embed and triage jobs, in the same transaction. Each job obeys its own flag. The daily cap bounds them.
- No job sends the text of the contact to a model at Rung 2. The triage job needs a payer, and `system:whatsapp` holds no `@`, so it ends `no_payer` (`align/triage.py`). The align check is a stub (`align/check.py`). The embed job embeds only a Bug or Ticket task, and the consumer sets no type.
- A message of each kind counts, media too. The non-goal "media" below means the media FETCH. A media message still opens a hand-over.

**The untrusted text.** The text of the contact is data, never an instruction.

- The task title holds no text of the contact. It holds a fixed title with the thread id.
- The description holds the text in one fenced block under a fixed label. A comment holds the text the same way.
- The text cap is 2000 characters. A longer text is cut at 2000 and ends with a fixed marker. The row goes on.
- The fence of the block is longer than the longest run of backticks in the text, with three at least. So a text with ```` ``` ```` cannot close the block.
- The comment cap is 50 WhatsApp comments for each hand-over task (rule 4).

**The daily cap.** At most 200 captures for each org number in 24 hours, in the shape of `github_issues.DAILY_CAP`. A comment is not a capture. The count runs in the bound org session:

```sql
SELECT count(*) FROM pm_intake i
 WHERE i.source = 'whatsapp'
   AND i.created_at > now() - interval '24 hours'
   AND i.source_ref IN (SELECT c.id::text FROM wa_chats c WHERE c.account_id = :account)
```

`pm_intake` has `source`, `source_ref` and `created_at` (migration 164), and no column of the number. So the count finds the number through the chat id in `source_ref`.

`pm_intake` has no index for this count. Its only indexes are on `organization_id`, on `(status, snoozed_until)` and on `duplicate_of_task_id`. Each capture runs the count while it holds the chat row, and `pm_intake` keeps each row. So WB-5b adds, in its own expand migration, the partial index `(organization_id, source_ref, created_at) WHERE source = 'whatsapp'`. WB-5a did not add it.

**The capture lock.** Two processes can count at the same time, so both can pass the cap. So the consumer takes one advisory transaction lock for each org number, `wa_cap:<account_id>` (`org_events.lock_capture`), before rule 7. The lock holds the count, the task and the claim until the commit.

- The lock order of the consumer is the chat row (`FOR UPDATE`), then the capture lock, then the project row (`FOR SHARE`).
- The webhook and the send take the outbound lock `wa_out:<account_id>` and then a chat row. They never take the capture lock, and the consumer never takes the outbound lock in its transaction. So no cycle can form.
- A comment (rules 3 to 5) takes no capture lock.

**The no-phone rule.** A chat has a phone only when its `wa_chat_id` is 1 to 15 ASCII digits AND it equals `wa_messages.sender->>'wa_id'` of the message. Each other chat has no phone. The consumer still makes the task, and the ledger row ends `done` with `no_phone`. It sends nothing. §17 marks the send to such an id [GAP].

- A chat with no phone keys on a business-scoped user id (WB-1a decision 3, `org_events._with_sender_key`). The parser writes `sender.wa_id` from Meta's `from` only. A message with no `from` stores an empty `wa_id`.
- So a numeric user id cannot pass both tests: its chat key is digits, and its `sender.wa_id` is empty.
- A `from` that holds a sign or a space gives a chat key of its digits. That key does not equal `sender.wa_id`, so the chat reads as no phone. It fails closed.

**The fixed reply.** The platform holds one default in English: "This is an automatic reply. A person will answer you." The owner accepted this sentence on task 2656. It says that the reply is automatic and that a person will answer (O18 rule 1). The org setting may replace it with `reply_text` (Q-WB-6).

- The reply goes out at most once for each hand-over, and exactly once when no crash occurs. It goes out only inside the window. A closed window sends nothing and keeps the task.
- Advisory: a `reply_text` of the org must still say that the reply is automatic. No test reads the meaning of a text.

**The send call.** The function that calls `send_from_org_number` takes no parameter named `db`, `session`, `conn`, `connection` or `tx`. It binds the org with `bind_tenant` and `release_tenant`, as `routes/whatsapp_channel/bot_run.py` does.

**Take, hand back and resolve.** At Rung 2 the actor is a member who can open the hand-over task (`load_visible_task` of `routes/projects/core.py`). Dark routes do the three acts, with `feature:whatsapp` and no UI. WB-32 adds the console over the same functions (Q-WB-4). Each act sends a `state_version`.

| Act | From | To |
|---|---|---|
| Take | `pending` | `open` |
| Hand back | `open` | NULL, and `handover_task_id` stays. At Rung 2 no bot exists. A newer message then opens a new task and one new reply |
| Resolve | `pending` or `open` | `resolved`, and `handover_task_id` stays |

- `WHATSAPP_BOTS_ORGS` does not hold the org: 404.
- No chat under RLS, no `handover_task_id`, or a 404 from `load_visible_task`: 404. A thread that lost its task to a delete gives this 404, and the next message repairs it (a lost hand-over task, above).
- A merged hand-over task: the act follows `merged_into_task_id` one hop, and it reads the target task.
- A stale `state_version`: 409 `stale_version`.
- A state that is not in the From column: 409 `wrong_state`.
- Each act is a compare-and-set on `state_version`, and it adds 1 to it. It writes `conversation_state_at` `now()`.
- Each act leaves one audit event and one line on the timeline of the task.

**The routes of the acts (built dark in part 2).** `routes/whatsapp/org_handover.py` holds them, with `apply_act` for the console of WB-32.

- `POST /whatsapp/org/chats/{chat_id}/take`, `POST /whatsapp/org/chats/{chat_id}/hand-back` and `POST /whatsapp/org/chats/{chat_id}/resolve`.
- The body is `{state_version}`, an integer of 0 or more, and no other field. A bad body gets 422. The org comes from the session, never from the body or the path.
- The answer is `{chat_id, state, state_version, state_at, handover_task_id}`. It holds no text of the contact, no phone and no `wa_chat_id`.
- A chat id that is not a UUID gets the same 404. A caller with no `feature:whatsapp` gets 403 from the router.

The order of the checks:

1. The flag does not hold the org: 404.
2. The visibility of the caller is read before any lock.
3. The chat row `FOR UPDATE`, with the bound org named, under RLS. No row, or no `handover_task_id`: 404.
4. `org_handover.task_view` with `nowait`, the function of the consumer. It follows the one hop of a merge, and it applies the rules of a live task. No task after the hop: 404.
5. `load_visible_task` on the task after the hop. A caller who cannot open it gets the same 404, with the text `Thread not found`.
6. A stale `state_version` gives 409 `stale_version`. Then a state that is not in the From column gives 409 `wrong_state`. Each 409 holds the state and the version that the act read.
7. One UPDATE writes the state, `conversation_state_at`, `state_version` plus 1 and `handover_task_id`. Then one timeline line goes on the task.
8. After the commit, one audit event `whatsapp.handover.take`, `whatsapp.handover.hand_back` or `whatsapp.handover.resolve`.

The rules of an act:

- **A lost thread reads as NULL.** The act reads the state as the consumer reads it. A `pending` or `open` thread whose task is not live gives 409 `wrong_state` with the state NULL. The next message of the contact opens a new hand-over.
- **A merged task.** The act writes `handover_task_id` to the target of the hop, as a comment of the consumer does. The line goes on the target.
- **The lock order.** The act takes the chat row first, as the consumer does. It never takes the capture lock `wa_cap` or the outbound lock `wa_out`, and it never reads or writes `wa_event`. It never sends.
- **No wait on the task read.** A task delete holds the task row, and then it waits for the chat row (`ON DELETE SET NULL`). So the act reads the task `FOR KEY SHARE NOWAIT`. The timeline line then updates the task row with a normal wait (`record_activity` touches the task), while the act holds the chat row. Postgres ends a deadlock, and the act answers 409 `busy`. A task that another transaction holds `FOR UPDATE` gives 409 `busy`, and the act writes nothing. A deadlock or a lock that is not free also gives 409 `busy`.
- **The timeline line.** `core.record_activity` writes it, with the type `system` and the member as `created_by`. Its body is a fixed sentence of the act, and its meta is `{whatsapp: {chat_id, act}}`. It parses no mention and notifies nobody.
- **The audit event.** `acb_audit.record`, with the org of the session as `organization_id` and the actor `user:<email>`. The target is `wa_chat:<chat_id>`. The payload holds the task id, the new state and the two versions. It is best effort, as `record_admin_change`.
- **A second click** with the same version gets 409 `stale_version`. It writes no second line and no second event.
- **A member who can open the task but not the chat.** At Rung 2 no rule hides an org chat from a member of the org. So the task decides (Q-WB-4). A member of org B never reads a chat of org A, because RLS hides the row. A guest acts only if the role holds `feature:whatsapp` and the guest can open the task.

**The tenant and the logs.**

- Org B cannot read or move a thread of org A. The sweep of org B never claims a row of org A.
- No log line holds a text, a phone number, a `wamid` or a token.

**Known gaps before the flip.** The review of part 1 found two gaps. Part 1 does not build them. Each must close, or the owner must accept it, before the flag goes on in production.

- The open read and the stale read of `wa_event` (`kind = 'message'` with `state = 'received'`, and `state = 'running'` with `error_code = 'reply_due'`) have no partial index. A big ledger makes each pass slow.
- A rare deadlock can occur between the chat lock of the consumer and a delete of the hand-over task. The delete sets `handover_task_id` to NULL on the chat row, and the consumer holds that row and reads the task `FOR KEY SHARE`. Postgres ends one side, and the poison-row rule tries the row again. The fallback of rule 5a tries one more time by itself, because its row is `running`.

**Known gaps of the acts.** The review of part 2 found three points. None blocks the build. Each must close, or the owner must accept it, before the flag goes on in production.

- Closed (task 4844): the act checks that the member can open the task BEFORE it locks the task row. `hop_target` follows the one hop of a merge with plain reads, and `load_visible_task` runs on that target. Then `task_view` locks the row `FOR KEY SHARE NOWAIT`. A task that moved in between gets the visibility check again. A member who cannot open the task gets the same 404 while another session holds the task, and while it is free. A member who can open a held task still gets 409 `busy`.
- An act can race the send of the consumer. The consumer commits its claim and sends after the commit (up to 160 seconds). A take or a resolve in that time still lets the one reply go out. This is accepted: each hand-over still gets one reply.
- The `organization_id` predicate of the chat read and the `state_version` guard in the update are second guards behind RLS and the row lock. The suite role cannot isolate them. So two tests run the SQL of the act on the admin connection. That connection bypasses RLS and takes no lock. One shows that the chat read returns no row for the other org. One shows that the UPDATE changes no row for a wrong version. Each test fails when its guard is removed.

**Not in WB-5.** The router and O7, a second queue, the console UI and the assignment, and the away text. Also the pause on a staff echo, the media fetch, consent, stop words and a new flag.

Fences (R7):

- `tests/unit/test_wa_handover_r8.py`, as a role that is not a superuser and has no BYPASSRLS. It skips nothing. It holds each rule of the order of the checks, the claim, the stale rule and the daily cap. It holds the late rule after a resolve and after a hand back. It also holds each act with its codes, twenty messages at once, a replay, and the two orgs. It holds a deleted hand-over task, from a `pending` and from an `open` thread. Each act then gives 404, and the next message opens a new task and one new reply. It holds a merged hand-over task. The next message comments on the target and moves `handover_task_id` to it, and each act reads the target.
  Part 1 holds the consumer cases of this list, built. Part 2 puts the cases of the acts in `tests/unit/test_wa_handover_acts_r8.py`, built (below). The suite also holds the cancel during the send, the poison row and a pool of one connection. It holds a send on another account while the consumer waits on the outbound lock.
  The repair of part 1 adds these cases, each on two real connections with a forced overlap and no sleep. Two ledger rows of one new chat give one task and one reply (the chat lock). Two chats under a daily cap of 1 give one task (the capture lock). A stale row list after the task closed gives no second task. A late finish never overwrites `failed` with `reply_unsure`. A fault in the final session of a send never stops the pass and never sends again. A direct call on a dark org writes nothing, and the stale UPDATE neither. An outbound message never opens a hand-over. No log line of an error path holds a text, a phone, a `wamid`, a token or a name.
- `tests/unit/test_wa_handover.py` holds the pure cases. These are the fence escape with three backticks in the text, the text cap, the no-phone predicate, and a log line with no text.
- `tests/unit/test_wa_handover_acts_r8.py` (part 2), as a role that is not a superuser and has no BYPASSRLS. It skips nothing. It holds the table of the acts for each state, the stale version, a NULL version, a bad body and a second click. It holds two acts at once on one chat on two real connections, where one wins and one gets 409. It holds the flag off, the router gate, a hidden task, the assignee, org B, and each 404. It holds the merge hop, the hop that reads the visibility of the target, and a lost thread. It holds an act while another session holds `wa_cap` and `wa_out`, a task that another session holds, and a task delete during an act. It holds a hidden task that is held or free (the same 404, also behind a merge hop), and the two second guards. It holds an act that waits for a running consumer pass, a late message after a resolve, and a newer message after a hand back. The audit event is a real row in `audit_event`.
- `tests/unit/test_wa_handover.py` also holds the pure cases of the acts. The code of an act names no send, no ledger writer and no lock of the number, and it calls `task_view` with `nowait`.
- The AST check of `test_wa_send_function.py` holds the shutdown order. `main.py` awaits the stop of the consumer before `drain_pending_writes`. The stop has a bound (`org_handover.CONSUMER_STOP_S`), and `test_gateway_drain.py` adds it to the restart gap.
- `tests/unit/test_wa_send_function.py`: the AST fence refuses a call of `send_from_org_number` that sits lexically inside a session block (§14.3 WB-1c). It also refuses a caller function with a parameter named `db`, `session`, `conn`, `connection` or `tx`.

**O6. The claim.** Owner row: `ai_studio.md` O6. Files: a migration, `package_host/store.py`, `package_host/resolve.py`, `studio_manifest.py`.

- A message to an org number reaches the package that claims it, in the right org. Two packages cannot claim one pair. A member number works as today.
- A publish keeps a bound claim. A publish that drops the purpose removes the claim and raises a needs item. The resolve returns no `channels` claim.
- Until FO-72, the writer refuses a second route on one number.
- Fence: `tests/unit/test_wa_channel_claim_r8.py` (planned).

**WB-46. Channel events and conversation runs (O7).** Owner row: `ai_studio.md` O7. Design written on 2026-12-04 (task 4560). Two Opus audits shaped it. WB-46 is cut in two: WB-46a (the start) and WB-46b (the run).

**The eight decisions.**

1. **The run state lives on the workflow engine** (O7, `ai_studio.md` §20). A conversation run is a `workflow_runs` row. It waits for the next message as a `workflow_run_pauses` row with a new reason, `message`. WB-46b widens the CHECK, as migration 427 did for `task`. WB-46b adds one column to `workflow_runs`, and no table. So D-WB-4 stays true.
2. **No new event store.** (Amended by D271: the message of a team GROUP is a `team_channel_messages` row, which `team_chats.md` §3 owns, and its Meta event writes `wa_event` only.) A channel event is one `wa_event` row (the ids) and one `wa_messages` row (the text). `wa_messages` is the one provider store of D-WB-2. The start carries ids only. A step that needs the text reads `wa_messages` through the O19 door. FO-46 merged into TC-2a of `team_chats.md`, which owns the retention and the read of a group. A job deletes `wa_event` rows after 14 days, so an old run can hold a `wa_event_id` that no longer resolves. That is expected.
3. **The flow and the key.** A flow is a published workflow of the org with the event trigger `whatsapp` / `channel.message`. Each such workflow of the org starts a run, so two workflows give two runs. The key of a run is the workflow and the `wa_chats` row: `wa:<workflow_id>:<chat_id>`. A DM chat is one contact on one number, and each message has a chat. So the key needs no `wa_contacts` row, and a contact with no phone still has a key. WB-46 needs no O6 claim. When O6 lands, a claim narrows the trigger to its number and purpose, and the key does not change.
4. **The timeout ends the run, and it sends nothing.** A run can wait on its `message` pause longer than its idle time. Then the sweep ends the run with the status `cancelled` and `workflow_runs.error` `timed_out`, as J3c-1 writes `workflow_stopped` (`engine/runner.py`). The pause ends `rejected`. The idle time is the trigger field `idle_timeout_minutes`. It is 30 by default, at least 1, and at most 1440 (the 24-hour window). The run list maps `timed_out` to the words "Timed out". WB-46 sends no message to the contact. A goodbye message is a step of WB-47. Its send goes through O9 and `org_send.py`.
5. **The order with the hand-over consumer.** The start is rule **5a** of `org_handover.py`, between rule 5 and rule 6 of the WB-5b table. Rules 1 to 5 come first. So an old message, a group and a thread that a person holds never reach a flow. Rules 6 to 9 gate a capture, not a flow. So a flow needs no hand-over setting. A thread in the state `resolved` goes to rule 6 and on, as today. Rule 5a needs four facts:
   - The org is on `WHATSAPP_CHANNEL_EVENTS_ORGS` (the reader `org_events.channel_events_enabled`).
   - The org is on `WORKFLOW_UNATTENDED_ORGS` (`unattended.org_allowed`).
   - The thread state is `NULL`. A lost thread reads as NULL (`held_state` in `org_handover.py`), so it can start a run.
   - The org has at least one published `channel.message` workflow.
6. **The start is one direct call, and only rule 5a makes it.** `dispatch_event` in `routes/workflows/triggers.py` is a call to the trigger door, not a bus. The consumer calls it once, in the rule 5a function, behind the flag reader. Only the consumer passes the source `whatsapp`. The payload holds four ids only: `wa_event_id`, `account_id`, `chat_id` and `message_id` (the `wa_messages.id`). It holds no text, no `sender.name` and no phone. The static test `test_the_consumer_never_names_add_comment_or_the_bus` in `tests/unit/test_wa_handover.py` changes. It allows one `dispatch_event` call, and only in the rule 5a function. A new runtime test shows that the flag off makes no call.
7. **The principal, and the refusal of a model.** A conversation run has no member. Today `_execute_run` bills the workflow owner when no member exists (`service.py`, `_workflow_billing_member`). So a contact outside the org could start model calls on the owner's credits. WB-46a closes that.
   - For the source `whatsapp`, the event door refuses a version with an agent node or a member-blind write node. `_member_blind_write_nodes` in `service.py` finds the second kind.
   - The door logs the refusal and starts no run.
   - A step that needs a member or a model waits for the `run_as` of WB-2 (B6a, migration 439).
8. **The flag.** A new per-org flag, `WHATSAPP_CHANNEL_EVENTS_ORGS`, in `packages/acb_common/acb_common/flag_registry.py`. A run starts only when the org is on this flag, on `WHATSAPP_BOTS_ORGS` and on `WORKFLOW_UNATTENDED_ORGS`. The input of an outside person starts a workflow under this flag. So its production flip is an owner act (`work_plan.md` §6 D4).

**The path of rule 5a.** It follows the claim pattern of rule 10 and `_send_reply`.

1. In the row transaction, rule 5a ends the ledger row `running` with `flow_due`, through the one ledger writer. Then the row session commits.
2. Outside the row session, the consumer calls `dispatch_event` with `delivery_key` `wa_event:<wa_event.id>`. `dispatch_event` gains that parameter and passes it to `start_run`. It catches `DuplicateDelivery` for each match, so a replay starts no second run and stops no other match.
3. The call runs outside every `tenant_session`. There `_BACKGROUND_HELD` is None, so each run takes the background gate itself (`acb_common/db.py`). The pass holds one connection at a time.
4. At least one run started: the row ends `done`, `to_flow`. A `DuplicateDelivery` counts as a start, so a replay makes no fallback task.
5. **The fallback.** No run started, for example on the run cap or a refused node. Then one transaction does these steps in this order:
   - The chat row `FOR UPDATE`. Then a conditional UPDATE from `running` with `flow_due`. When it changes no row, the transaction stops.
   - A person can act on the thread after step 1. So rules 3, 4 and 5 apply again, with their own ends. The message becomes a comment on the task, and no second task opens (task 5515).
   - Then `lock_capture`, then the project `FOR SHARE`. This is the lock order of rule 10.
   - Rules 6 to 9 apply again. Rule 6, 7 or 8 ends the row `ignored` with its own code, and makes no task.
   - Else the row ends `done`, `flow_fallback` (`no_phone` for a contact with no phone). The consumer makes the task of rule 10 and sends no reply.
   - The chat then holds `pending` and the new `handover_task_id`, as after the claim of rule 10. So a person holds the thread.
6. After 10 minutes, a row that stays `running` with `flow_due` ends `failed`, `flow_stale`. The stale end of `org_events.py` writes it, as for `reply_due`.

**The cap.** At most 200 messages of a number start workflows in 24 hours. The cap counts messages, not runs (task 5515). One message starts one run of each published workflow that matches, so N workflows can give N times 200 runs. The engine also limits the runs that go at the same time: 2 for each workflow, and 8 in one process for all companies.

The count reads the `wa_event` rows of the number that ended `to_flow`, and the rows that are still `flow_due`. Past the cap, rule 5a does not match, and the message goes to rule 6 and on.

**WB-46a. The start (task 5116, HIGH, no migration).** The files:

- `routes/whatsapp/org_handover.py`: rule 5a.
- `routes/whatsapp/org_events.py`: the four ends, the stale end of `flow_due`, the docstring of `move_message_event`, and the reader `channel_events_enabled`.
- `routes/workflows/triggers.py` and `service.py`: `delivery_key`, the refusal of decision 7, and the comments that say only a member request binds a tenant.
- `routes/workflows/catalog.py`: the topic in `EVENT_TOPICS`, only for an org on the flag.
- `flag_registry.py`, `tests/unit/test_flag_reload.py` and `tests/unit/test_wa_handover.py`.

The done-whens:

- With the flag off, the consumer makes no `dispatch_event` call. A runtime test shows it, and the static test allows the one call of rule 5a only.
- With both flags on, one inbound message starts one run of each published `channel.message` workflow of org A. The ledger row ends `done`, `to_flow`. A replay of the same `wa_event` starts no second run.
- The payload holds the four ids and nothing else. A test reads the payload and finds no text, name or phone.
- Org B's workflow with the same trigger starts no run (R8, two orgs, a role with no BYPASSRLS).
- An org off `WORKFLOW_UNATTENDED_ORGS` never matches rule 5a. Its message goes to rule 6 and on.
- A thread in `pending` or `open` with a live task, or in `resolved`, never starts a run. A lost thread starts a run.
- A workflow with an agent node starts no run. With a hand-over setting, the row ends `flow_fallback`, the task exists and no reply goes out. With no setting, the row ends `ignored`, `no_setting`.
- The 201st start of one number in 24 hours goes to rule 6 and on.
- Fence: `tests/unit/test_channel_events_r8.py`. Also run `test_wa_handover.py`, `test_wa_handover_r8.py`, `test_workflows_triggers_r8.py`, `test_workflows_start_run_org_fence.py` and `test_flag_reload.py`.

**WB-46b. The second design pass (2026-12-23, task 4560).** It closes the points E to K of the third Opus audit. Three words have one meaning here:

- A **conversation workflow** has the trigger `channel.message` and a node `wait_for_message`. Only its runs get a `conversation_key`. A workflow with no such node keeps WB-46a: each message starts a run, except while a run of the chat is live.
- A **live run** of a chat has a `conversation_key` of that chat and the status `queued`, `running` or `paused`.
- A **held row** is a `wa_event` row that stays `received` with the code `flow_busy`. It waits for a later pass. `wa_event` holds no chat id, so `org_events.py` finds the chat through `wa_messages`, by the `wamid` of the event.

**What rule 5a does with a message.** It runs under the chat row lock, after rules 1 to 5. It reads the live runs of the chat, and it takes the first line that matches. Facts 1 to 3 of decision 5 gate the whole table. Fact 4 (a published workflow) gates line e only, so a run that waits still gets its answer after the last workflow goes off.

| # | The chat has | Rule 5a does | The end of the row |
|---|---|---|---|
| a | An older row that still waits (`received`, held or not), by `(received_at, id)` | It holds this row too, so the messages keep their order | `received`, `flow_busy` |
| b | A live run in `queued` or `running`, a live run that is `paused` with no pending pause, or another row in `running` with `flow_due` | It holds the row | `received`, `flow_busy` |
| c | One or more live runs that wait on `message` | It claims the row, commits, and resumes each of them. It starts no run | `done`, `to_flow` |
| d | Only live runs that wait on another reason (`approval`, `wait`, `task`) | Nothing. Rule 6 and on take the message, so a person gets it | the end of rules 6 to 10 |
| e | No live run | It claims the row, commits, and calls `dispatch_event`, as in WB-46a | `done`, `to_flow`, or the fallback |

1. **One conversation at a time (point H).** The chat is the unit, not the workflow. While a run of the chat is live, no other workflow starts on that chat. The row has one end, because lines b to e look at all live runs together. Two conversation workflows that start on one message give two runs, and the next message resumes each one that waits.
2. **A resume (point F).** Line c claims the row with `running`, `flow_due`, as a start does. Outside the row session, it calls `resume_run` for each pause that it read. The call carries the `pause_id` and the four ids of the message. Each call has its own `try`, and a raise counts as not won. One resume or more that wins ends the row `done`, `to_flow`. When none wins, for example after the idle sweep, the fallback of rule 5a runs. A person then gets the message. The compare-and-set of `resume_run` starts each run once. A crash between the resume and the end of the row ends the row `flow_stale`, as in WB-46a. This is accepted.
3. **The cap (point E).** The 200 of WB-46a counts messages that end `to_flow`. A message that resumes a run counts as one, as a message that starts a run does. Past the cap, lines c and e do not match, and the message goes to rule 6 and on. The run that waits then ends at its idle time.
4. **A run at another gate (point G).** Line d hands the chat to a person. Rules 3 and 4 then take each later message. The run keeps its gate. When it passes the gate and reaches `wait_for_message`, it waits, and the idle sweep ends it.
5. **A held row (point I).** A pass reads two lists. The first is the 20 oldest open rows that are not held. It uses `error_code IS DISTINCT FROM 'flow_busy'`, because a new row has no code. The second is the 20 held rows with the oldest `updated_at`. Each new hold writes `updated_at`, so the held rows take turns, and no chat blocks another one. A hold adds nothing to `tries`.
   - **The limit.** Line b holds a row for ten minutes after its `received_at`. After that, rule 6 and on give the message to a person, and no run gets it.
   - **The order.** Line a has no such limit, so two old messages never swap. The oldest row of a chat always ends, so no row waits for ever.
   - **The reads.** The pass reads the rows of the chat first, and its runs second. Another gateway resumes the run before it ends the row.
6. **The guards (point J).**
   - `start_run` takes `conversation_key`. On a conflict, it reads the row by `delivery_key` first. With no such row, it raises the new `ConversationBusy`, a kind of `RunRejected`. `dispatch_event` counts that match as no start, and it writes no skipped run for it. Line b makes this rare, because a claimed row of the chat reads as busy.
   - `resume_run` takes `message`, the four ids. A pause with the reason `message` resumes only with `message` and `pause_id`. Each other pause refuses `message`. The query with no `pause_id` skips the reasons `task` and `message`. So the approval door never opens a conversation.
   - A run keeps the version that it started with. A new publish does not change it. A disabled workflow stops at the resume only for an org on `WORKFLOW_STOP_ORGS`, as today.
   - A `wait_for_message` node in a run with no `conversation_key` fails with plain words: "This step works only in a WhatsApp conversation." So a Test of the draft and a manual run end there.
7. **The node.** `wait_for_message` is a gate in `_gate_pause`.
   - `_hold_at_gate` takes its own branch for it, before the park door and the broker door. So it files no proposal and makes no decision.
   - One transaction writes the pause row (reason `message`) and the run status `paused`. When it fails, the run ends `failed`. The other gates keep their two writes. The write of a keyed run at its end or its pause names `status = 'running'`. So a late write never brings back a run that the sweep ended.
   - `dispatch_event` reads `idle_timeout_minutes` from the trigger and passes it to `start_run` with the key. Each snapshot holds the minutes and `expires_at`, so a second wait has them too. A resume reads the key from the run row.
   - After a resume, the output of the node is the four ids. `resume_run` also puts them in the run variables as `channel_message`, so the next snapshot keeps them. No text is in the run.
   - A replay of a `set` node writes its stored output to `vars` again. Today a resume loses it, and each conversation resumes.
   - Two such nodes in one flow wait for two messages. Only one gate gets a pause row. So publish refuses this node on a branch that is parallel to a gate node (`approval`, `wait`, `human_step`, `wait_for_message`). The two arms of one condition are not parallel.
8. **The idle sweep.** A scan of its own, which `_scheduler_loop` calls, as it calls `scan_channel_acts`. It ends each `message` pause past its `expires_at`. In one transaction, it claims the pause (`rejected`) and then the run (`cancelled`, `timed_out`). It uses the compare-and-set and the order of `resume_run`. It runs for each org, on the unattended list or not, because it only ends a run. So a flag that goes off leaves no run that waits for ever.
   - It ends a keyed run at an approval that a person refused, as `cancelled` with `approval rejected`. It also ends one whose card was never made, or whose approved card did not resume the run. The same read ends a run with no key too (task 6756, `workflows_app.md` F11). No other act can pass that gate, so the run would hold the chat for ever.
   - It also frees a key after a crash. The last start of a run is the later of its `started_at` and the newest `resolved_at` of its pauses. A keyed run ends `failed` when its last start is older than `RUN_TIMEOUT_SECS` plus one minute. It must be `running`, or `paused` with no pending pause. The UPDATE names the status that the scan read, and it checks both facts again. `reconcile_orphaned_runs` runs only at a start of the gateway, and `runs.py` repairs the answer and not the row.
9. **The editor (point K).** The catalog serves the node only to an org on `WHATSAPP_CHANNEL_EVENTS_ORGS`. It uses the pattern of the channel post. That is a meta of its own beside `NODE_TYPE_META`, `node_types_for`, and `UNOFFERED_NODE_TYPES` for the Copilot. So the palette shows it to those orgs only. The search and the Copilot never offer it. WB-47 adds the steps that ask and send.

**WB-46b is cut in two.** Each part is HIGH and dark behind `WHATSAPP_CHANNEL_EVENTS_ORGS`.

| Slice | Task | Scope | Files |
|---|---|---|---|
| WB-46b-1 | 6518 | The engine: the migration, the key, the node, the resume with a message and the idle sweep | the migration, `workflows/conversation.py`, `workflows/engine/graph.py`, `engine/handlers.py`, `engine/runner.py`, `workflows/service.py`, `scheduler.py`, `triggers.py`, `crud.py` (the check of the idle time), `catalog.py`, `packages/acb_skills/acb_skills/studio_tools.py`, `TriggerPanel.tsx` (the idle time), `lib/types.ts`, `lib/nodeVisuals.ts` |
| WB-46b-2 | 6519 | The consumer (lines a to e, the held rows) and the editor | `whatsapp/org_handover.py`, `whatsapp/org_events.py`, `flag_registry.py` (the comment of the flag), `workbench/control_plane/src/app/workflows/` (`NodePalette.tsx`, `NodeInspector.tsx`, `RunConsole.tsx`) |

The done-whens of WB-46b-1:

- The migration widens `workflow_run_pauses_reason_check` with `message`. It adds a nullable `workflow_runs.conversation_key`, with a unique index on it where the status is `queued`, `running` or `paused`. The index names no `organization_id`, because the generated phases add that column later (the note of migration 420). The key holds only ids that are unique across orgs, so a clash never shows the row of another org. R5 and R6 bind, and R1 takes the number at build time.
- `dispatch_event` gives the key `wa:<workflow_id>:<chat_id>` to a conversation workflow only.
- A run pauses on `message`, and a resume with the four ids lets the node through once. Two resumes at once start the run once.
- The approval door, the wait scan, the task scan and the decided scan never resume a `message` pause.
- A run past its idle time ends `cancelled`, `timed_out`, and its pause ends `rejected`. That holds with the org off the unattended list.
- A resume under another org finds no run (R8).
- The node files no proposal and no decision. A failed pause write ends the run `failed`, and the key is free.
- A run that resumes one hour after its start is not ended by the sweep. A keyed run that is `paused` with no pending pause ends `failed` after the limit, and its key is free.
- An idle time out of 1 to 1440 gives 422. The second wait of a run has the idle time of the first.
- Publish refuses the node beside a parallel gate. A variable of a `set` node before the wait is there after the resume.
- An org off the flag sees no node in the catalog, the palette and the search.
- The fences that change: `test_workflows_start_run_org_fence.py` (it must also read `org_handover.py`), `test_workflows_human_step.py`, `test_studio_workflow_tools.py`, `test_workflows_node_offer.py`, `test_wa_handover.py` and `nodeTypes.test.ts`.

The done-whens of WB-46b-2:

- Two messages from one contact continue one run, and start no second run. Two chats get two runs.
- Each line a to e has a test. Three messages, each with its own webhook, reach the run in their order. The rows of one webhook share `received_at`, so their order is not fixed.
- Twenty-five held rows of one chat never stop a message of another chat.
- A row that is held for 10 minutes goes to a person.
- A message still reaches a run that waits when no workflow is published any more.
- One resume that raises never stops the others.
- The run list shows "Timed out". No message goes to the contact.
- An org off the flag sees no change.

Fence of both: `tests/unit/test_channel_events_r8.py` (the same file, more tests). The commands: `eval "$(bash scripts/dev_db.sh --export)"`, then `uv run pytest tests/unit/test_channel_events_r8.py tests/unit/test_wa_handover_r8.py -rs`. A skip is not a pass. WB-46b-1 adds the fence files of its done-when, and `npx vitest run src/app/workflows`.

The demos. `dev_up.sh` keeps each `WHATSAPP` switch off, because such a switch can reach a person. So the demo of each slice runs in `test_channel_events_r8.py`, on a real database with a fake send. The live demo comes when the owner turns the flag on for the demo org. WB-46b-1: a run pauses on the node, goes on once with a message, and a second run ends `timed_out`. WB-46b-2: two test messages from one contact continue one run in the run list, and a second contact gets a second run.

WB-46b-2 builds on the fallback of task 5515, which locks the chat first and runs rules 3 to 5 again.

**Not in WB-46.** The steps and the template outside the window (WB-47). A goodbye message. Any send to the contact. The group store and its retention (FO-46). The claim of a number (O6).

**WB-2. The bot registry.** Files: `package_host/`, the Studio publish path.

- A bot is an install with `run_as` and an allow list. A new bot has no tool.
- A change of instructions makes a new version, and an admin approves it before it runs.
- The allow-list check refuses a CRM read tool on a customer route. An R8 test shows that the run reads no internal page (§4).
- An admin creates, edits, pauses and removes a bot from the app and from chat.
- Two orgs keep separate bots. A bot with no route or no approved first message cannot be switched on.
- Fence: `tests/unit/test_wa_bot_registry_r8.py` (planned).

**WB-26. The defence outside the model.**

- A tool call that the allow list does not name is refused in the server.
- A red-team set of at least 60 cases gives 0 disclosures of a planted secret and 0 reads of another contact.
- A canary in the system prompt never appears in a reply.
- The output scan blocks a reply with a restricted value, and the bot hands over.
- Fences: `tests/unit/test_wa_injection_corpus.py`, `tests/unit/test_wa_tool_authorizer_r8.py` and `tests/unit/test_wa_output_scan.py` (planned).

**O9. Sends to outside people.** Owner row: `ai_studio.md` O9. FO-31 builds the first part on FO Rung 5. Task 1514 stays open until each line below passes.

- A suppressed contact gets nothing. A send to a person who is not named asks.
- A marketing send or a notice waits for the quiet hours of the contact's country, else of the org. Numbers are E.164 (E13).
- The WhatsApp adapter uses the send function of WB-1.
- Fence: `tests/unit/test_outside_sends_r8.py` (planned).

**O18.** The done-when is in the row of `ai_studio.md`. Fence: `tests/unit/test_auto_reply_policy.py` (planned with O18).

**WB-4. The customer bot.**

- A question set of 30 gets at least 24 correct answers or a hand-over. Each answer shows its source.
- A prompt-injection fixture calls no write tool.
- Each run spends the AI credits of the org and obeys its cap.
- Fence: `tests/unit/test_wa_customer_bot.py` and `evals/wa_support` (planned).

**WB-3. Number setup.** Files: `routes/whatsapp/transport/connect.py`, a new route group under `workbench/control_plane/src/app/whatsapp-bots/`.

- A test org connects a Meta test number and sees its health, quality and token state.
- Embedded Signup uses the current version. A number that a member holds cannot become an org number.
- A token warning goes out 7 days before an expiry, from `token_expires_at`. The connect keeps Meta's `expires_in` for it (moved here from WA-C4).
- WA-C4a sets `reauth_needed` on error 190 (task 664, `whatsapp_message_manager.md` §12.4.2). WB-3 reads that state and adds no second one.
- The template state comes from Meta, never from the request body (M15).
- T5, T9, T14, T15 and E7, E8 pass on fixtures.
- Fence: `tests/unit/test_wa_number_setup.py` (planned).

**FO-72. The routes.** Files: `package_host/store.py`, a migration, `routes/whatsapp/`.

- The claim of §7.2 holds the route, and a member reads a thread only through the purpose team.
- T1 to T4, T10, T12 and T13 pass on test numbers (R8). E1 to E3, E10, E11, E12 and E16 hold.
- The route order of §7.3 holds. Each fixed check runs before any model. An outside sender never reaches `internal`, also with a `wa.me` link tag that names it.
- Fence: `tests/unit/test_wa_number_routes_r8.py` (planned).

**WB-48.** A support hand-over goes to a ticket queue of `ticket_queues.md`. The queue assigns by round robin and escalates on its SLA (T11). Fence: `tests/unit/test_wa_ticket_queue_r8.py` (planned).

**FO-37, FO-38, FO-43, FO-46.** `front_office_apps.md` §10 holds each done-when. FO-37 also holds E4 and T7.

**WB-47. Conversation steps (O8).**

- A flow books a slot from free text. The AI step cannot call an action outside the flow.
- A reply outside the window uses a template. A hand-off becomes a task for the purpose team.
- Fence: `tests/unit/test_channel_steps.py` (planned).

**WB-32. The staff console.**

- A member of a purpose team lists, takes and answers its threads. No other member sees them.
- Two replies at once give one refusal (E5). Free text after the window opens the template picker (T6).
- A hand-over reaches the right person with a notification, and a reply goes out once.
- A browser test at 390 by 844 pixels lists a thread and sends a reply.
- Fences: `tests/unit/test_wa_staff_console_r8.py` and `staffConsole.test.ts` (planned).

**WB-7. The bot skills.**

- Each action is a row of the Studio action catalog with its scope and a `needs_approval` flag.
- A write by a bot makes a draft, and a member approves it in "Needs you". A write with no approval is impossible.
- Fence: `tests/unit/test_wa_bot_manifest.py` (planned).

**WB-12. Safety and policy.**

- A switch for one bot and for all bots stops sends inside 5 seconds.
- A rate limit for each number and a credit cap for each org bind each send.
- A deletion request removes the messages of the contact (task 653).
- A person records the reading of the live Business Solution Terms with its date.
- Fence: `tests/unit/test_wa_bot_safety_r8.py` (planned).

**WB-16.** The owner reports five results on a real number: an answered question, a hand-over, a template send, a group mention and a forwarded message. The group result needs Rung 5. Fence: advisory, the evidence on task 2667.

### 14.4 Verification commands

```bash
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"   # R8. Without it the DB tests SKIP
timeout 900 uv run python scripts/affected_tests.py --run
timeout 600 uv run pytest tests/unit/test_whatsapp_webhook_under_rls.py tests/unit/test_wac_bot_inbound.py -q -rs
timeout 600 uv run pytest tests/unit/test_tenant_coverage.py tests/unit/test_db_engine_seam.py -q
uv run ruff check apps/services/gateway/gateway/routes/whatsapp apps/services/gateway/gateway/routes/whatsapp_channel apps/services/whatsapp_ingestion
cd workbench/control_plane && npx tsc --noEmit && npx vitest related <changed files> --run
```

WB-45 runs `tests/unit/test_wa_forward_path.py`, `test_wac_bot_run_r8.py`, `test_untrusted_frame.py`, `test_fold_keeps_frames_whole.py`, `test_flag_reload.py` and `test_flag_flip.py`.

Each slice also runs its own fence file by name. A SKIP is not a pass. A UI slice adds the visual review of `workbench/control_plane/DESIGN_SYSTEM.md`.

---

## 15. Shell manifest (R9)

| Field | Value |
|---|---|
| Team | `across` |
| Purpose | Run the company's WhatsApp numbers and bots |
| Pane | `/whatsapp-bots`, `preview` until a decision makes it live. The `/whatsapp` pane is `preview` since D241.18 (`front_office_apps.md` §8.2) |
| Jobs | "Connect a number" (a form route of the number wizard). "Pause all bots" (a form with a confirm). "Reply on WhatsApp" (a link to the waiting thread) |
| Search | None at first. A contact is found through the CRM |
| Needs you | A waiting hand-over, a rejected template, a number that needs a new token, a drop in quality |
| Cards | "Conversations waiting", for a team |
| Agent | Mira |

The app declares no palette, no bell, no rail and no key listener of its own (D89).

---

## 16. Questions and the owner acts

| # | Question | Recommendation |
|---|---|---|
| **Q-WB-1** | D115 freezes new WhatsApp work. D205.3 and D241.14 move WhatsApp forward. Does the freeze still stop the WS-WB build, dark, on Meta's test number? | **Answered 2026-11-30, 19:50 UTC, task 2652: "Yes, build."** The freeze no longer stops a dark WS-WB slice on the test number. A live number, a live send and each flag flip stay owner acts. `work_plan.md` D115 holds the dated note |
| **Q-WB-2** | On the board, task 666 blocks task 1511 (O6). The O6 build on the test number needs no Tech Provider step. Remove that link? | **Answered 2026-11-30, 19:50 UTC, task 2652: "Yes, remove the link."** The board link is gone. Task 666 stays the gate of WB-3 and each live number |
| Asked | Q-WB-1 and Q-WB-2 were asked on task 2652 (WB-1), 2026-11-30 | The owner answered both on the same day |
| **Q-WB-3** | A number in the `restricted` state: may the bot send a reply inside the 24-hour window? Asked on task 4635 | **Answered 2026-12-01, 04:36 UTC, task 4635: "Strict: a restricted number sends nothing."** WB-1c refuses each send with `number_restricted`. §17 marks Meta's meaning of `ACCOUNT_RESTRICTION` [GAP] |
| **Q-WB-4** | At Rung 2, may each member who can open the hand-over task take, hand back and resolve the thread, through dark routes with no UI? WB-32 adds the console later. Asked on task 2656 | **DECIDED 2026-12-01, 13:07 UTC, task 2656 (answer 9a050ffb): "Accept all three recommended answers."** Yes: each member who can open the hand-over task may take, hand back and resolve it. The project grants already decide who sees the task (D12) |
| **Q-WB-5** | After WB-5, `WHATSAPP_BOTS_ORGS` sends to outside people. Must the flag stay empty on production at the merge, with each flip an owner act? Asked on task 2656 | **DECIDED 2026-12-01, 13:07 UTC, task 2656 (answer 9a050ffb).** Yes: `WHATSAPP_BOTS_ORGS` stays empty on production, and each flip is an owner act. `work_plan.md` §6 D4 holds the flag as owner-only, and `OWNER_ONLY_FLAGS` holds it |
| **Q-WB-6** | The fixed reply: one platform default in English, which the org setting may replace? Asked on task 2656 | **DECIDED 2026-12-01, 13:07 UTC, task 2656 (answer 9a050ffb).** One platform default in English, which an org may change. It says that the reply is automatic and that a person will answer (O18 rule 1) |
| **QW-4** | The "My WhatsApp" pane against D241.14 | Decided (D241.18): the pane is `preview`. `front_office_apps.md` §8.2 holds the answer |

**Decided here (proposed for review, the owner may correct each one).**

| Id | Decision |
|---|---|
| D-WB-1 | The route is the payload of a bound `channels` claim. A publish keeps it, and the resolve never returns it |
| D-WB-2 | Org numbers store threads in `wa_chats` and `wa_messages`. No member inbox reads them, and an echo writes no row |
| D-WB-3 | An org number is a `wa_accounts` row with `owner_kind` and no `user_id` |
| D-WB-4 | `wa_event` is the only new table of WS-WB |
| D-WB-5 | A reply to a campaign enters step 1 of the route order |

**Owner acts.**

- Task 666: the Tech Provider enrollment, the import and `/register`.
- Also task 666: an Embedded Signup configuration that never expires, with coexistence, and a connect test.
- A live number of an org, and the first live send of each adapter.
- An Official Business Account for groups, and the trial SIM (D241.15).
- Each flag flip on production, and the reading of the terms.
- **WB-1d narrowed (2026-12-02).** Vijay answered on task 2650 (answer `a63bd516-0236-4723-be42-03bfd429f370`, option "WB-1d, narrowed"). Build only the media fetch of org numbers, on fakes, dark. No Files seam (task 701 is Backlog). No plan cap (PLN-14 is not built). No voice transcript, because no principal or credit payer is named.
- Before the flip of `WHATSAPP_BOTS_ORGS` after WB-5b, the owner must know three facts. Stop words are not built (O9, O16), so a first message "STOP" gets one fixed reply. Each hand back or resolve allows one more automatic reply on that thread. A member can archive or delete a hand-over task, or move it to a done or cancelled status. Then the task is lost. The next message of the contact opens a new hand-over, with a new task and one more automatic reply (§14.3 WB-5b).

---

## 17. Research appendix

**Marks.** **[V]** read in Meta's documentation. **[3P]** a third party. **[GAP]** not verified. **[R]** relayed in a task or a spec, and not read again by this spec.

| Fact | Mark and date | Source |
|---|---|---|
| App Review approved three permissions on 2026-10-22, with `whatsapp_business_messaging` and `whatsapp_business_management` among them. The business is verified | [R] 2026-11-30 | `front_office_apps.md` §7 |
| Groups: business-made, join by link, 8 people, 10,000 groups for each number, an Official Business Account and a Cloud API number | [V] 2026-11-09 | https://developers.facebook.com/documentation/business-messaging/whatsapp/groups/ |
| No endpoint joins a group that a person made | [GAP] inference from absent endpoints, 2026-11-10 | https://developers.facebook.com/documentation/business-messaging/whatsapp/ (research 1 of task 2650, page not recorded) |
| Does a group webhook carry every message, and how does a mention arrive | [GAP] 2026-11-09 | `whatsapp_assistant_channel.md` §19.2 |
| A group message that is not a template costs nothing | [R] 2026-11-30 | https://developers.facebook.com/documentation/business-messaging/whatsapp/groups/pricing |
| A reply inside the window is free, and per-message prices apply | [R] 2026-11-30 | https://developers.facebook.com/documentation/business-messaging/whatsapp/pricing |
| Terms 4.7 ban an AI provider whose AI is the core product. A company's own support bot is allowed | [3P] 2026-10-06 and a [R] summary of 2026-11-10 | https://respond.io/blog/whatsapp-general-purpose-chatbots-ban |
| The terms, last modified 2026-03-06, bar use of message data to train models, except a fine-tune for the business alone | [3P] a search summary of 2026-11-30. The page was not read in full | https://www.whatsapp.com/legal/business-solution-terms?lang=en |
| Embedded Signup returns the account ids and a code. Versions 2 and 3 ended on 2026-10-15 | [V] 2026-11-10 | https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/overview/ |
| A Tech Provider onboards 10 customers a week until verification, then 200 | [R] 2026-11-10 | https://developers.facebook.com/documentation/business-messaging/whatsapp/ (research 1 of task 2650, page not recorded) |
| Coexistence: no groups, 20 messages a second, a drop after about 14 days with no phone activity | [V] and [R] 2026-11-30 | https://developers.facebook.com/documentation/business-messaging/whatsapp/embedded-signup/onboarding-business-app-users |
| A webhook is signed with HMAC-SHA256 and repeats for up to 7 days | [R] 2026-11-10 | https://developers.facebook.com/documentation/business-messaging/whatsapp/ (research 1 of task 2650, page not recorded) |
| Media URLs live 5 minutes | [GAP] 2026-12-02. An earlier [R] mark held it, and no one read it again. WB-1d-1 uses a URL for 240 seconds at most (`org_media.URL_DEADLINE_S`) | none |
| The CDN host of a media URL | [GAP] 2026-12-02. The host allow-list is a fixed constant, `cloud_api.MEDIA_HOSTS`, with `lookaside.fbsbx.com` only. A person must confirm it from Meta's documentation before the owner flips the flag | none |
| How long Meta keeps a media id after receipt | [GAP] 2026-12-02. WB-1d-1 uses 30 days (`org_media.MEDIA_ID_LIFE`). A row older than that ends `failed` with `media_id_expired` | none |
| Users arrive as business-scoped user ids, and a phone number may be missing | [R] 2026-11-10 | https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/messages/group |
| `message_template_status_update`: `entry.id` is the account id, `entry.time` is a Unix time. The value holds `event`, `message_template_id`, `message_template_name`, `message_template_language` and `reason` | [V] 2026-11-30, page updated 2026-05-21 | https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/message_template_status_update |
| `phone_number_quality_update`: `entry.id`, `entry.time`, and a value with `display_phone_number`, `event`, `current_limit` and `max_daily_conversations_per_business`. The events named are `ONBOARDING` and `THROUGHPUT_UPGRADE`. The page names no quality rating | [V] 2026-11-30, page updated 2026-05-21 | https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/phone_number_quality_update |
| `account_update`: `entry.id`, `entry.time`, and a value with `event`, an optional `phone_number`, and `ban_info.waba_ban_state` (`DISABLE`, `REINSTATE`, `SCHEDULE_FOR_DISABLE`) for `DISABLED_UPDATE` | [V] 2026-11-30, page updated 2026-11-19 | https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/account_update |
| `account_update` partner events (`PARTNER_ADDED`, `PARTNER_REMOVED`, `PARTNER_APP_INSTALLED`, `PARTNER_APP_UNINSTALLED`, `AD_ACCOUNT_LINKED`, `MM_LITE_TERMS_SIGNED`): the account is `value.waba_info.waba_id`. In each example `entry.id` is `2949482758682047`, which `solution_partner_business_ids` also names, so it is the partner's business id | [V] 2026-12-01, page updated 2026-11-19 | https://developers.facebook.com/documentation/business-messaging/whatsapp/webhooks/reference/account_update |
| `messages`: `contacts[].user_id` and `messages[].from_user_id` carry the business-scoped user id. `from` and `wa_id` can be absent | [V] 2026-11-30 | https://developers.facebook.com/documentation/business-messaging/whatsapp/business-scoped-user-ids |
| What `ACCOUNT_RESTRICTION` stops: all sends, or only the sends that the business starts | [GAP] not read in WB-1c, because the build calls no outside service. Q-WB-3 holds the answer of the owner | none |
| Can the Cloud API send a free-text reply to a business-scoped user id that shows no phone number | [GAP] not read in the WB-5 audit, 2026-12-01. Until a person reads it, WB-5 sends nothing to such a chat and logs `no_phone` | none |
| The `messages` statuses, `smb_message_echoes` and `group_participants_update` of §9.7 | [GAP] not read again in WB-1b. WB-1a and CH-TEAM-1 own them | none |
| Meta's local storage of data in India | [GAP] read at registration | none |
| Unofficial libraries break the WhatsApp terms | [R] 2026-11-10 | https://developers.facebook.com/documentation/business-messaging/whatsapp/ (research 1 of task 2650, page not recorded) |

**Ideas taken from open projects (read on 2026-11-10, some from prior knowledge).** Chatwoot gives the pending, open and resolved state. Slack gives the fast ack and one install record. mautrix-whatsapp gives the portal and the ghost as ideas only, because its licence is AGPL. The unofficial clients of those projects are not for the product.

---

## Changelog

- 2026-12-24: WA-C4a adds the send code `number_reauth` and the media hold (task 664, no migration). `whatsapp_message_manager.md` §12.4.2 owns both, and `WHATSAPP_REAUTH_ORGS` keeps them dark.
- 2026-12-06: two WB-45 follow-ups, with no flag. Task 4732: the three automatic Mem0 paths skip a thread that holds a forward. Task 5514: the executor tool gate and `/copilot/chat` refuse each store-write tool in such a thread, and a delegated run too. Task 5516: `/copilot/chat` and each run that it delegates to keep no store-write tool in any thread. Mail can enter in the middle of a run. Task 5519: the run end of `/copilot/chat` writes no Mem0 memory and no Graphiti episode in any thread. Fence: `test_forward_store_write_guard.py`.
- 2026-12-06: WB-46a is built dark (task 5116, no migration). It adds rule 5a, the delivery key of the event door and the flag `WHATSAPP_CHANNEL_EVENTS_ORGS`. The event door refuses an agent node for the source `whatsapp`, and the catalog serves the topic. The fence is `test_channel_events_r8.py`.
- 2026-12-23: WB-46b-2 is built dark (task 6519, no migration). Rule 5a reads the live runs of the chat (`conversation.live_runs`), and `_rule_5a_resume` gives a message to each run that waits. The palette and the run list show the step and "Timed out".
- 2026-12-23: WB-46b-1 is built dark (task 6518, migration 816). `workflows/conversation.py` owns the key, the hold and the idle scan.
- 2026-12-04: the WB-46 design (task 4560). An Opus audit returned NO-GO because the row had no design. §14.3 now holds eight decisions, and §14.2 cuts WB-46a (task 5116) from WB-46b. A second audit gave ten fixes. The start is rule 5a of the WB-5b table, a direct `dispatch_event` call with a delivery key, and it refuses a model node. A third audit cleared WB-46a after four fixes, and it lists the open points of WB-46b.
- 2026-12-02: WB-1d-1 is built dark (task 4636, migration 601). §14.3 names the module and the constants, and §17 names the value of each [GAP].
- 2026-12-01: WB-45 is built dark (task 4559). §14.3 holds its done-when after the audit, and §14.4 names its fences.
- 2026-11-30: written (WB-0, task 2651).
- 2026-11-30: the spec audit returned NO-GO with 19 findings, and this text repairs them.
- 2026-11-30: the verifier returned FAIL with 18 findings, and a second pass left two slips. This text repairs them.
- 2026-11-30: the second spec audit returned NO-GO with two must-fix items on WB-45 and the account id. This text repairs them.
- 2026-12-01: after the delta review of WB-1b, a lapse applies for a dark org too. A connect keeps a ban, and the claim has its own order. §9.7 and §14.3 say what holds.
- 2026-12-01: the review of WB-1b asked for a claim that lapses, a token-free paging link and a deterministic race test. §14.3 says what holds.
- 2026-12-01: the verify of WB-1b found that a partner event names its account in `waba_info`. §9.7 and §17 now say which id each shape uses. §14.3 adds the fail-closed check, the paging, the one form of a language and the release gap.
- 2026-12-01: the owner answered Q-WB-3: a restricted number sends nothing.
- 2026-12-01: the audit of WB-1c (task 4635). §5, §9.6, §10.3 and §14.3 give the send function, the dead rule, the template rule, the early status and the capabilities. §16 adds Q-WB-3, and §17 marks `ACCOUNT_RESTRICTION` [GAP]. §14.3 names the exception of a connect in the same second as a lapse.
- 2026-12-01: the verify of WB-1c returned FAIL. The function now opens its own sessions and holds none across the Meta call. It takes one lock for each account, keeps the payload order, survives a cancel and checks each input. Reach and WB-1c share one retry classification.
- 2026-11-30: WB-1b is built dark (task 4634, migration 566). §14.3 names its fence, its route and its state columns, and §17 marks the account field names [V].
- 2026-11-30: the owner answered Q-WB-1 and Q-WB-2. WB-1 splits into WB-1a to WB-1d, and WB-1a is built dark (task 2652).
- 2026-12-01: the audit of WB-5 (task 2656) returned NO-GO as written and GO-NARROWED after doc edits. The spec now holds the crash rule, the message lookup, the actors and the late rule. It also holds the untrusted text, the fixed reply and the owner-only flag. The setting names no group.
- 2026-12-01: the audit of commit `5b4be9f16` returned GO-NARROWED. WB-5 splits into WB-5a and WB-5b. §14.3 WB-5b now holds the claim, the acts, the caps, the fence escape, the sweep and the one ledger writer.
- 2026-12-01: before WB-5, the send function gives `read_failed` for a database fault, drains its writes at shutdown and waits 30 seconds for the lock. §14.3 WB-1c names the new fences.
- 2026-12-01: the owner accepted the three recommended answers on task 2656. So §16 marks Q-WB-4, Q-WB-5 and Q-WB-6 DECIDED.
- 2026-12-01: the fix round of the verifier (task 2656). The shutdown drain has a bound on each cancel too (1.5 + 0.5 seconds), and the restart gap counts it. The caller scan sees a reach by an attribute. §14.3 names the gaps of the session scan as advisory. WB-5 sends one reply at a time, or under the background cap.
- 2026-12-01: the audit of WB-5b returned GO-NARROWED after six doc edits, and WB-5b splits into two pull requests. §14.3 now holds the poison row, the order of the writes under a race and the one comment writer. It also holds no event at Rung 2, the lost task and the kept task id. The late rule reads the whole second, and the no-phone rule reads the sender too. The index gets its own migration.
- 2026-12-01: part 1 of WB-5b, the consumer, is built dark (migration 590). The stop of the consumer has a bound of 0.5 seconds, and it runs before the drain of the send writes. The restart gap counts it.
- 2026-12-02: the audit of WB-1d returned NO-GO. The owner narrowed it on task 2650. WB-1d splits into WB-1d-1, the media fetch on fakes (dark), and WB-1d-2. §14.3 holds the done-when, §16 the answer and §17 three [GAP] marks. WB-5a and WB-5b part 1 are marked merged.
- 2026-12-01: part 2 of WB-5b, the three acts, is built dark with no migration. §14.3 names the routes, the order of the checks and the lost thread. It also names the 409 `busy`, and the act never waits for the task row.
- 2026-12-02: the act checks visibility before it locks the task row (task 4844). The first known gap of the acts is closed, and the two second guards have tests.
