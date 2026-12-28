# Named staff sign-in and the record of each change, for both operator consoles

<!-- ste-tier: strict -->

**Status: PLAN, 2026-12-28. Verified against code on 2026-12-28, at `main`
`dd6258663f`.** Task **6967** (OPC-ID-0), epic 2253. No slice is built.
Ishaan said yes to the 5 recommendations of §9 on 2026-12-28, and he named
the 2 admins of the Aroh console. He approved the build on the same day.

**Reviewed.** An Opus review of 2026-12-28 found 6 blockers in the first
text. §8.3 lists the repair of each one.

**This file owns** the plan that turns named sign-in on for each console, the
shape of one record, and the end of the shared key.
`operator_identity_and_access.md` keeps the identity model, the roles and the
decisions D64, D70, D71 and D72. This plan reopens none of them.
`operator_console_redesign.md` keeps the Team pages. `signin_and_joining.md`
keeps who makes a member.

**Intent page:** `research/operator_signin_2026-12/README.md`.

**Short paths in this file.** `cc/` is
`apps/services/customer_console/customer_console/`. `oc/` is
`workbench/operator_console/src/`. `gw/` is `apps/services/gateway/gateway/`.

---

## 1. What Ishaan asked, and how this plan reads it

Ishaan, chat, 2026-12-28:

```text
How do we plan a sign-in system for the operator console so that everybody's
task is recorded: who has changed what settings, and who is responsible for
each? Right now, it is task-based.
```

**The reading.** This plan reads "task-based" as "token-based". One shared
staff key opens the console today, so the log names nobody. He wants each
employee to be a named user.

**The two domains.** Metorite staff sign in with `@hathilabs.com`. Aroh staff
sign in with `@dewin.in`. Decision 1 of §9 asks him to confirm this reading.

**The answer in four lines.**

1. Most of the sign-in is built and off. Rung A turns it on with settings and
   2 small code changes.
2. The record has gaps. Rung B gives each change a person, an old value and a
   new value.
3. The shared key stays as an emergency path that raises an alarm. Rung C
   takes it out of the console app.
4. One code path serves both brands. A brand gives two settings: the staff
   domain and the Google client.

### 1.1 Scope

- The way in to the two operator consoles, for staff.
- The record of each write act of `operator_console_redesign.md` §5.
- "Last changed by, when" beside a price, a tier, a key and a customer.
- The emergency path, its alarm and its runbook.

### 1.2 Not in scope

| Not in this plan | Why |
|---|---|
| A new role, or a change of a role | `cc/operator_roles.py` owns the roles. §2.3 lists 2 differences for task 6964 |
| A menu entry | The redesign gives the record a place: Team, with the tabs Activity and Staff |
| Approval by a second admin (DEF-1) | `operator_identity_and_access.md` §9.1 owns it. Its trigger fired, and the owner has not decided |
| A record store outside the database (DEF-6) | Its trigger is the first outside audit |
| The sign-in of a customer | `signin_and_joining.md` owns it |
| A view of what a customer wrote | D64.5 |

---

## 2. What is built, what is off, and what is missing

### 2.1 The sign-in and the staff list

| Part | Built | On the Aroh console | On the Metorite console | Anchor |
|---|---|---|---|---|
| The staff list, with 3 roles | Yes | Table exists. The rows are not known | 2 admin rows on 2026-09-01 | `infra/customer_console/009_operator_identity.sql`, `cc/operators.py` |
| The session `cc_sess_`: 12 hours, 60 minutes idle | Yes | Off | Not known | `cc/operator_sessions.py:47-51` |
| The role check on each route | Yes | Off, because the shared key skips it | Not known | `cc/auth.py:495`, `cc/operator_roles.py` |
| A Google ID token, checked on the box | Yes (AROH-5) | Off. `OPERATOR_TOKEN_SOURCE` is not set | Not used. This console uses Supabase | `cc/operator_google.py`, `oc/lib/googleSignin.ts` |
| The `hd` check and the staff domain check | Yes | Off | Values set on 2026-09-02 | `cc/operators.py:129-212`, `:349` |
| The first admin from `OPERATOR_BOOTSTRAP_EMAIL` | Yes | Not set | Used | `cc/operators.py:650-697` |
| Add, change a role, deactivate | Yes | Off | Not known | `cc/main.py:2249-2365` |
| A deactivation ends each session | Yes | Off | Not known | `cc/main.py:2330-2335` |
| The switch `OPERATOR_IDENTITY_ENABLED` | Yes | **Off** | **Not known from the repo** | `oc/lib/identity.ts:24` |
| The way back, `OPERATOR_PASSPHRASE_FALLBACK` | Yes | Off | Not known | `oc/lib/identity.ts:121` |
| Activity and Operators pages | Yes | Show `breakglass` only | Not known | `cc/operator_activity.py`, `cc/main.py:2377` |
| The env names in the deploy templates | **No** | 6 names are missing, in 2 templates | 6 names are missing | `deploy/gcp/env/customer_console.env.template:14-27`, `deploy/gcp/env/operator_console.env.local.template`, `deploy/hostinger/customer_console.env.example:25-62` |
| A value that a release keeps | **No** | Each release renders both env files again from the templates | Not known | `deploy/gcp/render_env.sh:704-707` |

**"Not known" is a fact of this plan.** The repo does not say if the Metorite
console runs on names today. Slice OPC-ID-1 starts with a read of each box.

**A flip by hand does not last on Aroh.** `render_env.sh` writes both env
files again at each release. A value that is not in the deploy config goes
away. So the first flip needs a code change, and OPC-ID-1 makes it.

### 2.2 What happens on the Aroh console today

1. A person types the staff secret. The cookie keeps the secret itself, with
   no end date (`oc/app/api/operator/session/route.ts:126`).
2. The console app sends the shared key `CUSTOMER_CONSOLE_OPERATOR_TOKEN` for
   each call.
3. The Console skips the role check for that key (`cc/auth.py:498-524`).
4. Each record gets the actor `breakglass`. This is gap G15 of
   `signin_and_joining.md`.

### 2.3 What is missing

| # | Gap | Anchor | Slice |
|---|---|---|---|
| M1 | The record has no fixed shape. Each act puts its own keys in `detail`. No column holds the target | `infra/customer_console/001_customer_console.sql:341-351` | OPC-ID-3 |
| M2 | Many acts record no old value (§4) | §4 | OPC-ID-4 |
| M3 | A purge of a customer changes the actor to `[purged]` on that customer's rows. This removes the names of our staff too | `cc/main.py:6650-6656` | OPC-ID-3 |
| M4 | A named person whom the role check refuses leaves no record | `cc/auth.py:495-496`, `cc/main.py:1494-1549` | OPC-ID-3 |
| M5 | The door of the gateway gets no name. The customer's log says `operator` | `oc/lib/tenantDoor.ts:105-110`, `gw/routes/operator.py:162` | OPC-ID-6 |
| M6 | A use of the shared key writes one log line. No person gets an alarm. A read with the key leaves no record | `cc/auth.py:514-523` | OPC-ID-2 |
| M7 | No limit slows a wrong key or a wrong staff secret | No limit in `cc/`, `oc/` or the Caddy files | OPC-ID-2 |
| M8 | A refused sign-in writes a log line only. The first admin from the bootstrap writes no record | `cc/operators.py:505-630`, `:696` | OPC-ID-7, OPC-ID-2 |
| M9 | The session keeps the IP address of the console app, and not of the person | `cc/main.py:2038` | OPC-ID-7 |
| M10 | The Console keeps the Google subject at the first sign-in and does not compare it later | `cc/store.py:4864` | OPC-ID-7 |
| M11 | "Add" for a deactivated address answers 200 and changes nothing. The record says `operator.add` | `cc/main.py:2261-2285`, `cc/store.py:4830-4861` | OPC-ID-7 |
| M12 | No page shows "last changed by". Only the customer has an index for it | §6 | OPC-ID-5 |
| M13 | The deployment-key tool writes no record | `cc/deployment_keys.py:151`, `:200`, `:263` | OPC-ID-4 |
| M14 | A new API key keeps the maker as the word `operator` | `cc/main.py:10011`, `:6009` | OPC-ID-4 |
| M15 | A staff secret does not open the console while an old session cookie is there. The gate reads the session cookie first | `oc/lib/route.ts:49-58`, `oc/app/api/operator/session/route.ts:109-126` | OPC-ID-1 |
| M16 | A second writer puts rows in `control_audit` and does not call `_audit` | `cc/app_releases.py:398` | OPC-ID-3 |

**Two role differences, for task 6964 and not for this plan.** The redesign
§5 says "admin" for a vendor price, and the Console says `editor`
(`cc/main.py:5378`). "Delete a person" is admin in the console app only. The
Console route takes `editor`, and the record does not say which mode ran.
OPC-ID-4 records the mode.

---

## 3. The way in

### 3.1 The rule

This rule is for `directory` mode, and the Aroh console uses that mode. A
person gets in when three things are true (`operator_identity_and_access.md`
§4.1). No setting of this plan removes one of them.

1. Google says the account belongs to the Workspace of the brand. The Console
   reads the `hd` claim of the ID token, on the server.
2. The address is in the staff domain of the brand.
3. The staff list holds an active row for the address.

**A right address with no row gets no access.** The Console answers 403. The
page says "You are not on the operator registry. Ask an admin to add you."
(`oc/app/api/operator/google/callback/route.ts:88`).

**`registry` mode is different, and D71 stands.** In that mode the row is the
only check, and a row can permit a mail code. The owner chose it for the
Metorite console on 2026-09-02. This plan does not change that choice.

**A personal Google account gets no access.** Its token has no `hd`. Google
states that the server must check this claim
(`research/operator_signin_2026-12/vendors.md`).

### 3.2 One code path, two settings

Both consoles run the same files. The brand gives settings only.

| Setting | Aroh console | Metorite console | Where |
|---|---|---|---|
| `OPERATOR_GOOGLE_HD` | `dewin.in` | `hathilabs.com` | Console |
| `OPERATOR_STAFF_DOMAINS` | `dewin.in` | `hathilabs.com` | Console |
| `OPERATOR_GOOGLE_CLIENT_ID` | The client of Dewin | The client of Hathi Labs | Console and console app |
| `OPERATOR_GOOGLE_CLIENT_SECRET` | Its secret | Its secret | Console app |
| `OPERATOR_TOKEN_SOURCE` | `google` | `supabase` today (D70.1). §9 decision 5 | Both |
| `OPERATOR_SIGNIN_PROVIDER` | `google` | `google` | Both |
| `OPERATOR_ADMISSION_MODE` | `directory` | The owner's choice (D71) | Console |
| `OPERATOR_BOOTSTRAP_EMAIL` | The first admin | Used on 2026-08-30 | Console |
| `OPERATOR_CONSOLE_ORIGIN` | `https://operator.aroh.si` | The console address | Console app |
| `OPERATOR_PASSPHRASE_FALLBACK` | `1` before the flip, until OPC-ID-8 | The owner's choice | Console app |
| `OPERATOR_IDENTITY_ENABLED` | `1`, the last step | The owner's flip | Console app |

**The Metorite console and the token source.** A move to `google` there
removes the mail code of D71.3, because that source takes a Google token
only. So that move needs an explicit decision of Vijay. This plan does not
need it.

**The fence for "settings only".** The parity test of the redesign (§4.5 of
that spec) fails when a file outside its list reads `BRAND`. OPC-ID-1 adds one
case: no file under `cc/` and no sign-in file under `oc/` reads `BRAND`.

### 3.3 The first admin

1. Ishaan names the first admin of the Aroh console (§9 decision 2).
2. An agent sets `OPERATOR_BOOTSTRAP_EMAIL` to that address.
3. That person signs in with Google. The Console makes the admin row, one
   time, when the staff list is empty (`cc/operators.py:650-697`).
4. That admin adds the second admin in Team, Staff, on the same day.

**Two admins, and no shared sign-in.** Google gives the same advice for its
own console. The Console refuses to remove the last active admin with 409.

**If the staff list is not empty,** the bootstrap does nothing, and the
person sees only a 403 (`cc/main.py:2021`). The same is true for a bootstrap
address outside the staff domain (`cc/operators.py:682`). So OPC-ID-1 reads
the list first.

1. If the list holds an active admin of the staff domain, that admin adds the
   others.
2. If it holds none, a person signs in with the staff secret through the
   fallback. That person adds the first admin in Team, Staff.

### 3.4 A person joins, changes role, or leaves

| Event | Who acts | What happens |
|---|---|---|
| A person joins | An admin, in Team, Staff | Add the address and the role. The person signs in with Google |
| A role changes | An admin | The next request uses the new role. The Console reads the row on each request (`cc/store.py:4921`) |
| A person leaves | An admin | Deactivate. Each session ends in the same transaction. The row and the records stay |
| A person leaves, part 2 | The Workspace admin | Remove the Google account. Then check 1 fails too |
| A person comes back | An admin | Reactivate the same row. OPC-ID-7 makes "Add" say this (M11) |
| Google made a new account for an address | An admin | Reset the Google link of the row, with a reason. OPC-ID-7 adds this act with the subject check |

**Roles for employees.** Give `editor` to an employee, and `admin` to 2
people. D72 says to look at elevation again when the first operator is not an
owner. This plan causes that event. Elevation stays off until rung C, and
task OPC-ID-8 asks the owner again.

---

## 4. The record

### 4.1 The shape of one record

One table holds the record: `control_audit`. One function writes it: `_audit`
(`cc/main.py:1696`). This plan adds no second table and no second writer.

| Field | Where it lives | Today |
|---|---|---|
| Who | `actor`, the address | Built for a named session |
| What kind of actor | `actor_kind`, a new column | Missing |
| The act | `action` | Built |
| The target | `target_kind` and `target_id`, 2 new columns | Missing |
| The customer | `organization_id` | Built |
| The old value, the new value | `detail.old`, `detail.new` | Missing on most acts |
| The reason | `detail.reason` | Built on 4 acts |
| The result | The action `refused` for a refusal | Partly (M4) |
| The time | `created_at` | Built |

**`actor_kind` has 5 values:** `staff`, `breakglass`, `member`, `deployment`
and `system`. Only a `cc_sess_` session gives `staff`. A caller cannot send it.

**An old row has no kind.** The migration fills nothing in. A page shows an
empty kind as "kind not recorded", and never as staff.

**The migration.** One file adds 3 columns that can be empty, and one index on
`(target_kind, target_id, created_at DESC)`. It takes the next free number at
build time (R1). It is additive (R6). The test
`tests/unit/test_operator_activity.py:474-485` pins the columns on purpose, and
the slice changes it in the same pull request.

**This amends one line of `operator_identity_and_access.md` §7:**
"`control_audit` gains no column". The reason of that line stays true. The
plan adds no second column for the actor.

**Nobody edits a record from the console.** No route updates or deletes a row.
The purge is the one exception, and OPC-ID-3 changes its rule. The purge
removes the actor on each row where `actor_kind` is not `staff`. An old row
with no kind loses its actor, as today. The purge also removes a member
address from `target_id`, and from the values inside `detail.old` and
`detail.new`.

**One writer.** `cc/app_releases.py:398` writes rows by its own SQL today
(M16). OPC-ID-3 moves it to `_audit`, with the kind `system`.

### 4.2 Each write act, and its gap

"Who" is right on each row for a named session. The table lists the other
fields. An act with "None" has a full record today.

| Act of the redesign §5 | Action | Has today | The gap |
|---|---|---|---|
| Create a customer | `org.provision` | Slug, owner | The name and the seats. A repeat writes no row |
| Start a paid plan | `subscription.activate_manual` | The new plan, seats, term | The old plan. A typed reason |
| Add credits | `credits.grant` | The amount, a reason code | The old and new balance. The reference |
| Change the seat count | `seat.count` | From, to, reason | None |
| Give a seat | `seat.assign` | Address, plan | None |
| Release a seat | `seat.release` | Address, plan | A release that frees nothing still writes a row. Mark it as no change |
| Change a seat tier | `seat.tier_change`, `seat.tier_schedule` | From, to, date. The schedule row names who asked | The later apply says `system`. Copy the asker from the schedule row into `detail.asked_by` |
| Cancel the change | `seat.tier_cancel` | The dropped tier | The present tier |
| Make owner (Aroh) | `member.make_owner` | Address | The old role |
| Remove a person, revoke an invite | `member.remove` | Address, old state | None |
| Delete a person | `member.remove` | The same | The mode. Remove and delete look the same |
| Rename the organization | `org.rename` | Old name, new name | None |
| Suspend, resume, cancel, mark deleted | `org.lifecycle` | From, to | The reason is optional (`cc/main.py:553`). Make it mandatory |
| Purge the data | `org.purge` | Slug, counts | A reason. The customer's side writes no record |
| Issue an API key | `key.issue` | Prefix, label | The key row says `operator` as its maker (M14) |
| Revoke an API key | `key.revoke` | Prefix | A reason |
| Bind or order a tier's models | `catalog.binding` | The new order | The old order |
| Remove a tier's models | `catalog.unbind` | The old order | None |
| **Set a tier price** | `catalog.tier_rate` | Tier, task, unit | **The old price and the new price** |
| Set a profit goal | `catalog.tier_margin` | The new values | The old values |
| Set the credit price | `catalog.credit_price` | The new value | The old value |
| **Set a vendor price for a model** | `catalog.profile` | The model name | **Each changed field, old and new** |
| Try a decision, speech or an image | `catalog.try` | Tier, model, cost | None |
| Add or edit a model | `catalog.capability` | Model, task | The old values |
| Remove a model | `catalog.capability_removed` | Model, task | None |
| Refresh prices | `catalog.feed_sync` | Counts | The price of each changed model |
| Add or replace a vendor key | `provider.credential.install` | Vendor, label | The old label. Never the key |
| Remove a vendor key | `provider.credential.revoke` | Vendor | The label. A reason |
| Add an operator | `operator.add` | Address, role | M11 |
| Change a role, deactivate | `operator.update` | The new role and state | The old role and state. A reason |
| Take down a form | 4 actions | Form, name, reason, each step | None |
| Open or close an elevation | `operator.elevate` | Reason, end time | None |
| Sign in, sign out | `operator.signin`, `operator.signout` | Address, role | The session id. The IP of the person (M9) |

The action names come from the audit of 2026-12-28. The builder reads each
name again in `cc/main.py` at build time.

**Acts that the redesign does not list.** Vendor set-up (connect, adopt, undo,
fix) writes through the same writers. A discount code writes `discount.issue`.
The deployment-key tool writes nothing (M13).

**A value that is a secret never enters a record.** A key record holds the
prefix and the label. The fence of OPC-ID-4 fails on a record that holds a
field named `key`, `secret` or `token`.

### 4.3 The door of the gateway

The door has 9 acts (`gw/routes/operator.py:219-222`). Seven change the
customer's own data: `purge`, `rename`, `form_close`, `member_add`,
`member_remove`, `member_make_owner` and `organization_provision`. Two read:
`form_find` and `form_read`. The gateway records the actor `operator` for each
(`gw/routes/operator.py:162`). The purge records nothing on that side (`:404`).

**The design: ask first, then act with a ticket.** The form takedown uses the
first half of this pattern today.

1. The console app asks the Console for the act, with the person's session.
2. The Console checks the role. It writes a record `asked`, with the person,
   the customer and the target. It makes a ticket.
3. The console app calls the gateway with the ticket.
4. The gateway redeems the ticket at the Console, with its deployment key.
5. The gateway does exactly the act that the ticket names. Its own log says
   `operator`, with the id of the `asked` record.
6. The session that asked tells the Console `done` or `failed`.

**The ticket.** Each rule has a done-when in §7.1.

- A ticket is a random secret. It is not the id of a record, because a
  `viewer` reads those ids in Activity.
- A new table `operator_ticket` keeps its hash. The table is in the Console
  ladder and is not tenant-scoped, as the `operator` table is.
- The row binds the act, the customer, the target, the mode or the new value,
  the operator, and an end time of 5 minutes.
- The Console redeems a ticket one time, in one statement.
- At that moment the Console checks again that the operator is active and has
  the role.
- The gateway compares the act, the customer and the target of its request
  with the row. A difference is a refusal.
- The deployment key needs a new capability to redeem. No deployment key can
  make a ticket.

**The acts with no ticket.** The 2 reads need none. The 2 checks before a
company is made need none. Each of the 7 writes needs one.

**The emergency path gets a ticket too.** A call with the shared key gets a
ticket of the kind `breakglass`. It names nobody, and it raises the alarm of
§5.2. Then `require` does not lock the emergency path out.

**The form takedown stops taking a name.** Today the gateway reads `staff`
from the body (`gw/routes/operator.py:559-574`). With a ticket, it takes the
name from the Console and ignores that field.

**Why not send the name to the gateway.** A name in a header is input. A
person who holds the two gateway tokens can send any name. A ticket holds no
name. The Console made it for a named session, so nobody can forge the actor.

**What it closes.** G15: each write of the door has a name and a role check.
G16: the gateway can take a purge again, because an admin ticket proves the
rank. Task 6630 keeps the decision to turn the purge on.

**The flag.** `GATEWAY_OPERATOR_TICKET` has 3 values: `off`, `report` and
`require`. It starts at `off`. In `report`, the gateway logs a write with no
ticket and does it. In `require`, the gateway refuses it with 403.

**What the customer sees.** The customer's log names the product support
team, and the id of the record. It does not name our employee. §9 decision 4.

---

## 5. The end of the shared key

`operator_identity_and_access.md` §6.4 keeps the shared key as the emergency
path. This plan makes it loud, and then takes it out of daily use.

### 5.1 The four steps

| Step | What changes | Who can lock nobody out |
|---|---|---|
| 1. Names on, way back open | `OPERATOR_IDENTITY_ENABLED=1` and `OPERATOR_PASSPHRASE_FALLBACK=1` | The staff secret still opens the console. Its acts read `breakglass` |
| 2. The alarm | Each use of the shared key writes a record and raises an alarm | No change of access |
| 3. Way back closed | `OPERATOR_PASSPHRASE_FALLBACK` off | Only after the gate of §5.3 |
| 4. The key leaves the console app | The console app has no `CUSTOMER_CONSOLE_OPERATOR_TOKEN` | The Console keeps the key for the runbook |

### 5.2 The alarm

1. Each use of the shared key writes one record with `actor_kind`
   `breakglass`. A read writes one too, at most one for each route in a minute.
2. Team, Activity shows a red line: "The emergency key was used 3 times in the
   last 7 days." The line is there on both brands, with no setting.
3. The log line holds its facts in the message. Today they sit in `extra`, and
   the service has no formatter that prints `extra`.
4. On Aroh, a log alert of Google Cloud sends mail for the line
   `operator.breakglass`. On Metorite, the owner chooses the alert (DEF-7).
5. A wrong shared key has a limit of 5 in a minute for one address. The
   sixth answers 429, and the Console writes one record.
6. Only a wrong key counts. A correct key always passes, so the limit cannot
   stop the emergency path.
7. The console app limits a wrong staff secret in the same way, and writes a
   log line. It has no database, and OPC-ID-8 removes the staff secret.

### 5.3 The gate before step 3 and step 4

Do step 3 only when all 4 are true. Post the evidence on the task.

1. Two admins signed in with Google in the last 7 days.
2. `control_audit` holds no `breakglass` record for 7 days.
3. Each script that used the shared key has a deployment key, or is on a list
   that Ishaan read. OPC-ID-2 makes the list from the records.
4. One person did the runbook of §5.4 on the test stack.

### 5.4 The runbook for a lock-out

OPC-ID-2 writes `docs/operator_break_glass.md` and one script for the box. The
script uses the shared key. It can add, promote and reactivate an operator. It
can also suspend a customer and revoke a key, for the hour when Google is down.

| Case | Until OPC-ID-8 | After OPC-ID-8 |
|---|---|---|
| Google sign-in fails for all | Set `OPERATOR_PASSPHRASE_FALLBACK=1` in the deploy config, and release | The script does the urgent act. Nobody signs in until Google is back |
| The last admin left the company | The script adds an admin | The same |
| A wrong setting refuses each person | Unset `OPERATOR_IDENTITY_ENABLED` in the deploy config, and release | Correct the wrong value in the deploy config, and release. The flag stays on |
| The fix must not wait | The staff secret | The rollback that OPC-ID-8 tried one time: the build before it, with the staff secret and the key |

**Change the deploy config, not only the file on the box.** A release writes
the env files again (§2.1).

**The login page prints "unset `OPERATOR_IDENTITY_ENABLED`" today**
(`oc/app/login/page.tsx:191-193`). After OPC-ID-8 that advice locks each
person out, so OPC-ID-8 removes the line.

**After each use:** change the shared key (G7), and write who used it and why
on the task. Entra gives the same advice: an alarm on each use, and a review.

**An agent does not use the shared key on production.** It is gate G6.

---

## 6. Who is responsible: "last changed by, when"

**The rule.** The stamp comes from the record. No table gets an `updated_by`
column. Then the stamp and the log cannot disagree.

| Thing | `target_kind` | `target_id` | Where the stamp shows |
|---|---|---|---|
| A tier price | `tier_rate` | tier and task | AI, tier drawer |
| A tier (its models, its goal) | `tier` | tier and task | AI, Tiers row |
| The credit price | `credit_price` | `global` | AI, beside the tabs |
| A vendor key | `provider_key` | vendor | AI, Models, vendor row |
| A customer's API key | `org_key` | prefix | Customer, Overview |
| A model | `model` | model name | AI, Models row |
| A customer | `org` | organization id | Customer, header |
| An operator | `operator` | address | Team, Staff row |

**The read.** `GET /activity/last` takes up to 100 targets and returns the
newest change of each. It reads the new index. A `viewer` may call it.

**Only a change that happened sets the stamp.** The read uses a list of
actions in `cc/operator_activity.py`. It leaves out `refused`, `asked`,
`failed`, a try call, and a row that changed nothing. So the stamp never
names a person who only tried.

**The stamp.** "Changed by Priya, 3 days ago". One press opens Team, Activity
with a filter on that target. The row shows the old value, the new value and
the reason. A target with no record says "No record before 2026-12-28".

**Activity gets 4 filters:** the person, the customer, the target and the
dates. Today it has the person, the action and the customer.

---

## 7. The slices

Three rungs (D211). Each rung ends in a demo on production. No slice is only
a setting on Aroh, because a release writes the env files again (§2.1).

| Slice | Task | What a person gets | Tier | Flag | Test | Rollback |
|---|---|---|---|---|---|---|
| **OPC-ID-1** | 6968 | Names on the Aroh console. The deploy config holds each value, a staff-secret sign-in clears an old session, then the settings | HIGH | `OPERATOR_IDENTITY_ENABLED` | The walk of §8.1 on the test stack, then on production | Unset the flag, restart the console app |
| **OPC-ID-2** | 6969 | The alarm, the red line, the limit, the runbook and its script, a record for the bootstrap | HIGH | None. It adds records | `tests/unit/test_operator_breakglass.py` (new), R8 | Revert the pull request |
| **Demo A** | 6970 | Ishaan signs in with Google. He adds one operator. Activity shows his name | | | A walk on `operator.aroh.si` | |
| **OPC-ID-3** | 6971 | One shape for each record: the migration, `_audit`, `actor_kind`, the purge fix, a record for a role refusal | HIGH | None. Additive | `tests/unit/test_operator_record.py` (new), R8 | The columns can stay empty. Revert the code |
| **OPC-ID-4** | 6972 | The old value and the new value on each act of §4.2 | HIGH | None | The same file. One case for each row of §4.2 | Revert the pull request |
| **OPC-ID-5** | 6973 | The stamp "last changed by", and the 4 filters of Activity | STANDARD | None. Reads only | `tests/unit/test_operator_activity.py`, and `oc` vitest | Revert the pull request |
| **Demo B** | 6974 | "Who changed the Balanced price?" in 2 presses | | | A walk on `operator.aroh.si` | |
| **OPC-ID-6** | 6975 | The door of the gateway takes a ticket | HIGH | `GATEWAY_OPERATOR_TICKET` | `tests/unit/test_operator_door.py`, R8 | Set the flag to `off` |
| **OPC-ID-6f** | 6976 | The flip of `GATEWAY_OPERATOR_TICKET` to `require` on Aroh (D265 C) | HIGH | The same | 7 days of `report` with no act that lacks a ticket | Set the flag to `report` |
| **OPC-ID-7** | 6977 | A record for a refused sign-in, the subject check, the person's IP, "Reactivate" | HIGH | None | `tests/unit/test_operator_signin.py`, R8 | Revert the pull request |
| **OPC-ID-8** | 6978 | The shared key leaves the console app. The staff secret goes (task 709) | HIGH | `OPERATOR_PASSPHRASE_FALLBACK` off | The gate of §5.3, and `oc/lib/identity.test.ts` | The rollback of §5.4, tried one time on the test stack |
| **Demo C** | 6979 | A test use of the emergency key raises the alarm in 5 minutes | | | A walk on the test stack and on production | |

**Order.** OPC-ID-1 and OPC-ID-2 start at the same time. OPC-ID-3 is next,
and OPC-ID-4, OPC-ID-5, OPC-ID-6 and OPC-ID-7 need it. OPC-ID-5 also needs
OPC-4 of the redesign (task 6965). OPC-ID-8 is last.

**The Metorite console.** Tasks 708, 712 and 709 own its turn-on, and the
owner holds them. Each code slice here serves both consoles. §9 decision 5.

### 7.1 Done-when for each slice

**OPC-ID-1**

1. Both Aroh templates, of the Console and of the console app, render each
   value of §3.2 from the deploy config. A second release keeps the flip.
2. The Hostinger example names the same values.
3. A sign-in with the staff secret clears an old session cookie (M15).
4. The task holds the state of each box: the flag, the mode and the number
   of active admins. It holds no value of a secret.
5. The 6 cases of §8.1 pass on the test stack.
6. `OPERATOR_PASSPHRASE_FALLBACK` is on before the flag goes on.
7. Two admins signed in on production, and one act of each shows their name.

**OPC-ID-2**

8. A call with the shared key writes a record with the actor `breakglass`.
   OPC-ID-3 adds the kind.
9. Sixty reads of one route in a minute write one record.
10. The sixth wrong key in a minute from one address answers 429. A correct
    key from the same address still passes.
11. The log message holds the method and the route.
12. The bootstrap writes one record `operator.bootstrap`.
13. `docs/operator_break_glass.md` exists, and one person did each case on the
    test stack.
14. The script adds, promotes and reactivates an operator, suspends a customer
    and revokes a key. Each act writes a `breakglass` record.

**OPC-ID-3**

15. The migration adds 3 columns and one index, and old code runs with it.
16. `_audit` refuses a call from an operator route with no `target_kind`.
17. A request with a body field or a header named `actor_kind` changes nothing.
18. A purge keeps the address on each record with `actor_kind` `staff`. It
    removes the actor of each other row of that customer, old rows too.
19. A purge leaves no member address in `target_id`, `detail.old` or `detail.new`.
20. An `editor` who calls an admin route leaves one `refused` record with the
    address and the route.
21. `cc/app_releases.py` writes through `_audit`.

**OPC-ID-4**

22. Each row of §4.2 with a gap has a case that reads `detail.old` and
    `detail.new` from a real database.
23. A price record holds the old price and the new price as numbers.
24. No record holds a field named `key`, `secret` or `token`.
25. A suspend with no reason answers 400.
26. The apply of a seat tier change holds `detail.asked_by`.

**OPC-ID-5**

27. `GET /activity/last` returns the newest change of each target, from the index.
28. A `refused` row, an `asked` row and a try call do not change the stamp.
29. Each place of §6 shows the stamp on both brands.
30. A `viewer` reads the stamp and the filtered Activity.

**OPC-ID-6**

31. With `require`, the gateway refuses a write with no ticket with 403.
32. A ticket works one time. A second use answers 403.
33. A ticket of an `editor` does not open a purge or a delete.
34. A ticket for customer A does not open an act on customer B.
35. A ticket to remove person A does not remove person B.
36. The id of an `asked` record, from Activity, opens nothing.
37. A ticket of a person whom an admin deactivated after the ask opens nothing.
38. A deployment key cannot make a ticket.
39. A call with the shared key gets a `breakglass` ticket, and the act works
    with `require`.
40. The form takedown ignores a `staff` field of the body.
41. The Console holds `asked` and `done` records with the person's address.

**OPC-ID-7**

42. A Google token that passes the signature and fails a check writes one
    record `operator.signin_refused`. A token that fails the signature writes none.
43. The Console keeps the token source with the subject. It compares a subject
    only with one of the same source.
44. A sign-in with a different Google subject for the same address answers 403.
45. An admin resets the Google link of a row, with a reason, and it writes a record.
46. "Add" for a deactivated address answers 409, and the text says "Reactivate".
47. The session holds the address that the console app read from the browser
    request, and a mark that the console app stated it.

**OPC-ID-8**

48. The env of the console app has no `CUSTOMER_CONSOLE_OPERATOR_TOKEN`.
49. `rg OPERATOR_CONSOLE_STAFF_SECRET workbench/` returns nothing.
50. The login page does not print "unset `OPERATOR_IDENTITY_ENABLED`".
51. The task holds the evidence of each point of §5.3, and of one rollback on
    the test stack.

---

## 8. How we check it

### 8.1 The walk of OPC-ID-1

Run it on the Aroh test stack first, with real Google accounts.

| # | Who signs in | Expected |
|---|---|---|
| 1 | The address of `OPERATOR_BOOTSTRAP_EMAIL`, with an empty staff list | In, as admin |
| 2 | A `@dewin.in` account with a row | In, with the role of the row |
| 3 | A `@dewin.in` account with no row | 403, "You are not on the operator registry" |
| 4 | A personal Google account whose row an admin added by mistake | 403 |
| 5 | A deactivated person with an open session | The next press answers 401 |
| 6 | A person with the staff secret, while an old session cookie is there | In, and the acts read `breakglass` |

After case 2, do one write. Read the record: the actor is the address.

### 8.2 The commands

```bash
# The Console half, on a real Postgres (R8). Name the files.
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_operator_record.py tests/unit/test_operator_breakglass.py -q -n 2
uv run pytest tests/unit/test_operator_activity.py tests/unit/test_operator_signin.py -q -n 2
uv run pytest tests/unit/test_operator_door.py tests/unit/test_operator_roles.py -q -n 2

# The console app.
cd workbench/operator_console && npm run typecheck && npm run test
```

### 8.3 The two cases that a reviewer must hunt

An Opus agent read this plan against the code on 2026-12-28. It found 6
blockers, and this text holds the repair of each one.

**The lock-out case.** Each change of the way in has a way back that needs no
Google sign-in. §5.4 says which, before and after OPC-ID-8.

| What the review found | The repair |
|---|---|
| A release on Aroh writes the env files again, so a flip by hand goes away | Done-when 1, and §5.4 |
| The subject check refuses each Metorite admin after a move of the token source | Done-whens 43 and 45 |
| After OPC-ID-8, "unset the flag" opens a door that has no key | §5.4, done-whens 50 and 51 |
| `require` refuses each act of the emergency path | Done-when 39 |
| The staff secret fails beside an old session cookie | Done-when 3 |
| A limit on the key can stop a correct key | Done-when 10 |

**The forged-name case.** A record must never name a person who did not act.

| The rule | The done-when |
|---|---|
| Only a session gives the actor and the kind `staff` | 17 |
| A ticket binds the act, the customer and the target | 34, 35 |
| A ticket is a secret, and it works one time | 32, 36 |
| A ticket dies with the person's access | 37 |
| A member's act through a deployment key has the kind `member` | 18 |
| The gateway takes no name from a request | 40 |
| The stamp names only a person who changed the thing | 28 |
| A reused address does not get the old person's row | 44 |

---

## 9. The decisions for Ishaan

| # | The question | The recommendation |
|---|---|---|
| 1 | Is the reading of §1 right? Does each console take one staff domain: `@dewin.in` on Aroh, `@hathilabs.com` on Metorite? | Yes. One domain for each console. A Hathi Labs person who must help on Aroh gets a `@dewin.in` account |
| 2 | Who are the first 2 admins of the Aroh console, and which role do employees get? | Ishaan and one more person of Dewin as admin. `editor` for each employee |
| 3 | How long does the staff secret stay as the way back, and who gets the alarm? | 30 days after the flip, then OPC-ID-8 removes it. The alarm goes to Ishaan's address and to the red line in Activity |
| 4 | Which name does a customer see in its own log for an act of our staff? | The product support team and a ticket id. Not the name of the employee |
| 5 | Do we ask Vijay to turn names on for the Metorite console with these steps? | Yes, after Demo A. Tasks 708, 712 and 709 are his |

**Decided, 2026-12-28.** Ishaan said yes to each of the 5 recommendations. The
record is answer `79d72818` on task 6967. Each recommendation is now the
decision.

**The 2 admins of the Aroh console, 2026-12-28.** Ishaan named them in chat,
and task 6967 holds the record.

| Order | Address | Role |
|---|---|---|
| First | `vijay.v@dewin.in` | admin |
| Second | `ishaan.pilar@dewin.in` | admin |

This is a decision only. The role write stays a step of the flip (§9.1), and
it needs Ishaan's yes on the task.

**The build, 2026-12-28.** Ishaan approved the build of the slices of §7. Each
slice ships dark. A flag flip, a production act and a role write each need a
yes on the task from the owner of that product.

**The roles.** Ishaan asked for one super admin and for staff assigned to
customers, on both consoles. Slice OPC-ID-9 owns that plan. It is not in this
file yet.

### 9.1 The owner-gated steps, and who does each

| Step | Gate | Who |
|---|---|---|
| Make the Google client for the Aroh console, of type "Internal", in the Dewin organization | G1, an outside account | Ishaan. The redirect is `https://operator.aroh.si/api/operator/google/callback` |
| Put the client id and its secret in the secret store of `aroh-prod` | `secrets` | Ishaan, through `scripts/secrets.sh`. No value in chat |
| Set the `OPERATOR_*` values on the Aroh boxes | G2, `env-write` | An agent, in a dated window of `.claude/OWNER_GRANTS.md`. The window of today ends on 2026-12-30 |
| Name the first admin, and add each employee | G5, a role write | Ishaan |
| Flip `OPERATOR_IDENTITY_ENABLED` on Aroh production | G3, `enforcement-flip` | An agent, after Ishaan's yes on the walk of the test stack |
| Make the log alert in `aroh-prod` | `deploy` | An agent, in the dated window. It grants no IAM role |
| Use the shared key on production | G6 | A person only. Never an agent |
| Change the shared key after a use | G7 | Ishaan |
| Flip `GATEWAY_OPERATOR_TICKET` to `require` | `enforcement-flip` | An agent, after Ishaan's yes on task OPC-ID-6f |
| Give the deployment key of each box the capability to redeem a ticket | `customer_console.md` §8, gate 7 | Ishaan's yes, then an agent on the box |
| Turn `OPERATOR_PASSPHRASE_FALLBACK` on, and later off | `enforcement-flip` | An agent, after Ishaan's yes. Off only after the gate of §5.3 |
| Remove the staff secret and the shared key from the console app | G4, `env-write` | An agent, after Ishaan's yes on task OPC-ID-8 |
| Move the Metorite console to the token source `google` | A change beside D70.1 and D71.3 | Vijay only |
| Each of these steps on the Metorite console | The same gates | Vijay |

---

## 10. The outside evidence

`research/operator_signin_2026-12/vendors.md` holds each fact and its source
page. The plan takes 8 patterns from Stripe, Cloudflare, the Google Admin
console, Microsoft Entra and OWASP. That file lists them in its last section.
