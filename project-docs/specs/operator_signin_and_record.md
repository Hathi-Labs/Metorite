# Named staff sign-in and the record of each change, for both operator consoles

<!-- ste-tier: strict -->

**Status: PLAN, 2026-12-28. Verified against code on 2026-12-28, at `main`
`dd6258663f`.** Task **6967** (OPC-ID-0), epic 2253.
Ishaan said yes to the 5 recommendations of §9 on 2026-12-28, and he named
the 2 admins of the Aroh console. He approved the build on the same day.

**The build, 2026-12-28.** OPC-ID-1 (task 6968) merged, with code and config
only. No setting has a value yet, and no flag moved. OPC-ID-2 (task 6969),
OPC-ID-3 (task 6971) and OPC-ID-4a (task 6972) had open pull requests on that
day. OPC-ID-4b (task 7024) merged. OPC-ID-9a (task 7017), the role `super_admin`,
is built on its branch and ships dark behind `OPERATOR_SUPER_ADMIN` (§11.3).
OPC-ID-5 (task 6973), the stamp and the filters of §6, is built in PR 5318.

OPC-ID-9b (task 7018), the customers of a staff person, is built in two parts on its
branches and ships dark behind `OPERATOR_CUSTOMER_SCOPE` (§11.4).

OPC-ID-6 (task 6975) is built in three parts, and it ships dark behind
`GATEWAY_OPERATOR_TICKET` (§4.3).
The board holds the state of each slice, so read the task and not this line.

⛔ **Do not build the Google flip. D278, 2026-12-28 (task 7027).** The mail of
`dewin.in` is on Microsoft 365, so a Google token of the Aroh staff has no
`hd` claim. The Google sign-in of §3 can admit nobody on Aroh. A walk on the
test stack proved it on 2026-12-28. A person now signs in with a code by mail
and then a passkey: `operator_passkey_signin.md` owns that plan.

**What D278 changes in this file.** §3.1, §3.2, the Google steps of §3.3 and
§3.4, the walk of §8.1 and the Google rows of §9.1 are history. Point 1 of the
gate of §5.3 reads "with a passkey". Decision 1 of §9, one staff domain for
each console, is withdrawn for Aroh: an admin adds any address. The record
(§4), the shared key (§5), the stamp (§6) and the roles (§11) do not change.

**The slices that change:** OPC-ID-1 (the flip), OPC-ID-7 and OPC-ID-8. §17
of `operator_passkey_signin.md` has one line for each open task. Ishaan
decided D278 for Aroh. Vijay decided it for the Metorite console on 2026-12-29.

**Reviewed.** An Opus review of 2026-12-28 found 6 blockers in the first
text. §8.3 lists the repair of each one.

**This file owns** the plan that turns named sign-in on for each console, the
shape of one record, and the end of the shared key.
`operator_identity_and_access.md` keeps the identity model, the roles and the
decisions D64, D70, D71 and D72. Sections 1 to 10 reopen none of them.
Section 11 changes D64.3, D70.2 and D71.6. The owner amended them in D277 on
2026-12-28.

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
| A new role, or a change of a role, in sections 1 to 10 | `cc/operator_roles.py` owns the roles. Section 11 adds `super_admin`. §2.3 lists 2 differences for task 6964 |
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
| The role check on each route | Yes | Off, because the shared key skips it | Not known | `require_operator` and `_enforce_role` in `cc/auth.py`, `cc/operator_roles.py` |
| A Google ID token, checked on the box | Yes (AROH-5) | Off. `OPERATOR_TOKEN_SOURCE` is not set | Not used. This console uses Supabase | `cc/operator_google.py`, `oc/lib/googleSignin.ts` |
| The `hd` check and the staff domain check | Yes | Off | Values set on 2026-09-02 | `cc/operators.py:129-212`, `:349` |
| The first admin from `OPERATOR_BOOTSTRAP_EMAIL` | Yes | Not set | Used | `cc/operators.py:650-697` |
| Add, change a role, deactivate | Yes | Off | Not known | `cc/main.py:2249-2365` |
| A deactivation ends each session | Yes | Off | Not known | `cc/main.py:2330-2335` |
| The switch `OPERATOR_IDENTITY_ENABLED` | Yes | **Off** | **Not known from the repo** | `oc/lib/identity.ts:24` |
| The way back, `OPERATOR_PASSPHRASE_FALLBACK` | Yes | Off | Not known | `oc/lib/identity.ts:121` |
| Activity and Operators pages | Yes | Show `breakglass` only | Not known | `cc/operator_activity.py`, `cc/main.py:2377` |
| The env names in the deploy templates | Yes, since OPC-ID-1 | Rendered, and blank. No setting has a value | The two example files name each value | `deploy/gcp/env/customer_console.env.template`, `deploy/gcp/env/operator_console.env.local.template`, `deploy/hostinger/customer_console.env.example`, `deploy/hostinger/operator_console.env.example` |
| A value that a release keeps | Yes, since OPC-ID-1 | Eight `AROH_OPERATOR_*` settings feed both templates at each render | Not known | `operator_setting` in `deploy/gcp/render_env.sh` |

**"Not known" is a fact of this plan.** The repo does not say if the Metorite
console runs on names today. A read of each box comes before the flip.

**A flip by hand does not last on Aroh.** `render_env.sh` writes both env
files again at each release. A value that is not in the deploy config goes
away.

**OPC-ID-1 closed the gap of the templates.** Before it, each Aroh template
lacked 4 names, and the console app also lacked the `OPERATOR_GOOGLE_HD` hint.
Now both templates take each value from the deploy config, so a release keeps
a flip. The flip is a change of the config, and it needs no code.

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
| M2 | Many acts record no old value (§4) | §4 | OPC-ID-4a, OPC-ID-4b |
| M3 | A purge of a customer changes each actor with an `@` sign to `[purged]` on that customer's rows. This removes the names of our staff too | `purge_org_registry` in `cc/main.py` | OPC-ID-3 |
| M4 | A named person whom the role check refuses leaves no record | `require_operator` and `_enforce_role` in `cc/auth.py`, `_audit_refusals` in `cc/main.py` | OPC-ID-3 |
| M5 | The door of the gateway gets no name. The customer's log says `operator` | `oc/lib/tenantDoor.ts:105-110`, `gw/routes/operator.py:162` | OPC-ID-6 |
| M6 | A use of the shared key writes one log line. No person gets an alarm. A read with the key leaves no record | `cc/auth.py:514-523` | OPC-ID-2 |
| M7 | No limit slows a wrong key or a wrong staff secret | No limit in `cc/`, `oc/` or the Caddy files | OPC-ID-2 for the key, OPC-ID-2b for the staff secret |
| M8 | A refused sign-in writes a log line only. The first admin from the bootstrap writes no record | `cc/operators.py:505-630`, `:696` | OPC-ID-7, OPC-ID-2 |
| M9 | The session keeps the IP address of the console app, and not of the person | `cc/main.py:2038` | OPC-ID-7 |
| M10 | The Console keeps the Google subject at the first sign-in and does not compare it later | `cc/store.py:4864` | OPC-ID-7 |
| M11 | "Add" for a deactivated address answers 200 and changes nothing. The record says `operator.add` | `cc/main.py:2261-2285`, `cc/store.py:4830-4861` | OPC-ID-7 |
| M12 | No page shows "last changed by". Only the customer has an index for it | §6 | OPC-ID-5 |
| M13 | The deployment-key tool writes no record | `mint`, `register` and `grant` in `cc/deployment_keys.py` | OPC-ID-4b |
| M14 | A new API key keeps the maker as the word `operator` | `issue_key` and `_mint_missing_key` in `cc/main.py` | OPC-ID-4b |
| M15 | A staff secret does not open the console while an old session cookie is there. The gate reads the session cookie first | `oc/lib/route.ts:49-58`, `oc/app/api/operator/session/route.ts:109-126` | OPC-ID-1 |
| M16 | A second writer puts rows in `control_audit` and does not call `_audit` | `cc/app_releases.py:398` | OPC-ID-3 |

**Two role differences, for task 6964 and not for this plan.** The redesign
§5 says "admin" for a vendor price, and the Console says `editor`
(`cc/main.py:5378`). "Delete a person" is admin in the console app only. The
Console route takes `editor`, and the record does not say which mode ran.
OPC-ID-4b records the mode.

---

## 3. The way in

⛔ **History since D278 (2026-12-28).** This section describes the Google
sign-in. It cannot admit the Aroh staff. Read `operator_passkey_signin.md`
for the way in. §3.3 and §3.4 stay true for who adds a person and who leaves.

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
| `OPERATOR_GOOGLE_HD` | `dewin.in` | `hathilabs.com` | Both. The Console makes the check. The console app only narrows the account list of Google |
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
that spec) fails when a file outside its list reads the brand. The login page
and its sign-in component (`oc/app/login/page.tsx`, `oc/app/login/SignIn.tsx`)
are on that list. They take words from the brand, and they decide nothing.

OPC-ID-1 added one case, `test_no_signin_code_reads_the_brand` in
`tests/unit/test_aroh_operator_signin_settings.py`. No file under `cc/` reads
the brand, and no file of `oc/` that decides a sign-in reads it.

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
and `system`. Only a proved named session gives `staff`: a `cc_sess_` token, or
the act that makes one. That act is a sign-in, or the bootstrap of the first
admin. Each one writes its record in the same transaction as the session row.
A caller cannot send the kind.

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
The purge is the one exception, and OPC-ID-3 changes its rule. Today the purge
removes each actor with an `@` sign, and it keeps each other actor.

**The rule of OPC-ID-3.** The purge has 4 parts:

1. **It keeps an address in `actor` only on a row of the kind `staff`.** A row
   with no kind counts as not staff, so an old row loses its address.
2. **It removes the actor of each `member` row**, with an `@` sign or without.
   An actor that is only a word, such as `system`, stays on the other rows.
3. **It empties `target_id`** when the target is a member, or holds an `@` sign.
4. **It cleans each token with an `@` sign** from the values of `old`, `new`,
   `reason`, `note`, `why` and `label`. OPC-ID-4a adds `reference`. One shape
   stays: a model name with a version number, such as `vertex/claude@2024`.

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
| Suspend, resume, cancel, mark deleted | `org.lifecycle` | From, to | The reason is optional (`LifecycleRequest` in `cc/main.py`). Refuse a blank one with 400, for each of the 4 moves |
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
| Refresh prices on a timer (`_feed_autosync` calls `_feed_sync_once`, in `cc/main.py`) | None | Nothing. It writes one log line | It writes only the list-price table `vendor_price_feed` and its log `feed_sync_log`. It changes no price that a customer pays. It writes no record. The timer is off by default (`CUSTOMER_CONSOLE_FEED_SYNC_HOURS`). No slice yet. A later slice decides |
| Add or replace a vendor key | `provider.credential.install` | Vendor, label | The old label. Never the key |
| Remove a vendor key | `provider.credential.revoke` | Vendor | The label. A reason |
| Add an operator | `operator.add` | Address, role | M11 |
| Change a role, deactivate | `operator.update` | The new role and state | The old role and state. A reason |
| Take down a form | 4 actions | Form, name, reason, each step | None |
| Open or close an elevation | `operator.elevate` | Reason, end time | None |
| Sign in, sign out | `operator.signin`, `operator.signout` | Address, role | The session id. The IP of the person (M9) |

The action names come from the audit of 2026-12-28. The builder reads each
name again in `cc/main.py` at build time.

**OPC-ID-4 has two halves.** The rows with M9 and M11 stay with OPC-ID-7.

| Half | Task | The rows with a gap |
|---|---|---|
| OPC-ID-4a, money | 6972 | 9 rows: the paid plan, the credits, the order of a tier's models, the tier price, the profit goal, the credit price, the vendor price, a model, and "Refresh prices" by a person |
| OPC-ID-4b, people, keys and customers | 7024 | 13 rows: create a customer, release a seat, change a seat tier, cancel the change, make owner, delete a person, the 4 lifecycle moves in one row, purge, issue and revoke an API key, add and remove a vendor key, change an operator |

**Eight rows of OPC-ID-4b have no old value to compare.** Each one records the
field that its gap names, and not `old` and `new`:

- Create a customer: the name and the seats.
- Release a seat: the mark for no change.
- Change a seat tier: `detail.asked_by`.
- Delete a person: the mode.
- Purge the data: the reason.
- Issue an API key: the maker.
- Revoke an API key: the reason.
- Remove a vendor key: the label and the reason.

**Acts that the redesign does not list.** Vendor set-up (connect, adopt, undo,
fix) writes through the same writers. A discount code writes `discount.issue`.
The deployment-key tool wrote nothing (M13). OPC-ID-4b adds the record.

**What OPC-ID-4b settled at build:**

- **Create a customer.** Only a repeat by an operator writes `changed: false`. A
  repeat by a box writes no row, because anybody can send its signup form.
- **Delete a person.** The word is `purge`, as in the door of the gateway. The
  gateway sends one body for both acts, so its record holds an empty `mode`.
- **The deployment-key tool.** The kind is `system` and the actor is
  `system:deployment-keys`. A `register` of a box that is there writes no row.
- **A reason** has 500 characters at most. A row that no purge reads loses each
  address in its reason.
- **A purge** also drops `asked_by` and `created_by`.

**A value that is a secret never enters a record.** A key record holds the
prefix and the label. The fence of OPC-ID-4a fails on a record that holds a
field named `key`, `secret` or `token`.

**A person can also paste a key into a free field.** Task 7040 closed these
paths with two masks:

- `write_audit` removes a whole key from each field of each record. A field with
  typed words loses the secret half alone too: a reason, a label, a note, a
  reference, a name, a description and the sentence of a refusal. Any other
  field keeps text of that shape, because a long model name looks the same. An
  address field is one of them.
- A door masks the words itself when another table keeps them, or when it cuts
  them. Elevation and the seat count do it.
- In a typed field, each run of 43 characters or more with small and capital
  letters becomes `[key]`. So a link to a Google document loses its id, and a
  long model name in the sentence of a refusal goes too.
- The answer to the caller keeps the typed text, and a 422 does too. Only the
  person who typed the text reads it. One exception: a refusal that cuts the
  typed text masks it before the cut, so its answer shows `[key]`.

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

**The rulings of the build (audit of 2026-12-29).** They fill gaps, and they
change no decision.

| Point | The ruling |
|---|---|
| The parts | A is the Console, B is the gateway, C is the console app and the deploy. They merge in this order |
| The flag in the console app | It reads the same `GATEWAY_OPERATOR_TICKET`. `off` means no ask, no header and no record. One deploy setting renders both files |
| A bad ticket in `report` | A bad ticket, a key with no capability and a silent Console are each logged with their own reason, and the act goes on |
| A silent Console in `require` | The gateway answers 503 and does nothing |
| A retry | The console app asks for a new ticket for each try. The 7 acts are safe to repeat |
| `organization_provision` | It has no customer before the Console create. So the ask comes after that create and before the gateway write. A failed ask is a "pending" answer and never an error, because the body holds the only copy of the organization key |
| The other acts | The ask comes before the first write on each side |
| The role of each act | `operator_tickets.ACTS` holds it. An admin for `purge`, `form_close` and `member_remove` with the mode `purge`. An editor for the others. The two purges also need the elevation window, on a box that asks for one |
| The id in the logs | It is the id of the ticket row. The `asked` record holds it as `ticket_id`. It opens nothing |
| The box | A deployment key redeems only for a customer that `org_placement` puts on its box |
| The words of a form | A takedown keeps its own 4 actions, so it never writes two `asked` rows |
| A lost answer | The result `unconfirmed` stays a third result beside `done` and `failed` |
| A close before the redeem | A closed ticket opens nothing (`ticket_closed`). So a slow box cannot do an act that the record calls failed |
| The words in the table | A close takes the address and the typed words out of the row. For a ticket that nobody closed, the next ask does it one day after the expiry. A close after that answers 404 |
| A slow Console | The console app waits 5 seconds for an ask and for a close. A late ask counts as a failed one |
| A lost ask in `report` | A takedown can then have two `asked` rows, one from the ticket and one from the old route. `require` has no such case |
| Before `require` | The box key must be proven. The log must show `operator_ticket_used` for a real act in `report`, and no `ticket_no_capability` |
| A purge and an ask at the same time | The purge locks the row of the customer, and the ask holds it. So no ticket stays behind |
| The purge of a customer | It deletes the tickets, because a target can be the address of a member. The console app closes the ticket of a purge before the registry purge |
| The capability | `door_redeem`. No live key holds it. Do not add it to `cc_key.sh` with no condition: a release would then mint a wider key |

**The three routes.** `POST /orgs/tickets` makes a ticket. `POST
/orgs/tickets/close` records the result, and only the person who asked can call
it. `POST /registry/tickets/redeem` is for a box, and it refuses an operator.

The ask holds the row of the caller, and then the customer. It needs a live session
(task 7109). It has a short time limit for a lock, and then it answers 503.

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
5. A wrong shared key has a limit of 5 in a minute. The sixth answers 429,
   and the Console writes one record. The limit is one bucket for the box, and
   not one for each address. The Console listens only on the local address, so
   each caller has the same one.
6. Only a wrong key counts. A correct key always passes, so the limit cannot
   stop the emergency path. A token of another key scheme answers 401 and does
   not count, because a wrong setting is not a guess.
7. The console app limits a wrong staff secret in the same way, and writes a
   log line. It has no database, and OPC-ID-8 removes the staff secret.
   OPC-ID-2b (task 7021) makes this limit, and OPC-ID-2 does not. A wrong
   secret in the staff cookie writes a line too: the 1st, the 10th, the 100th
   and so on in a minute, with the number.

### 5.3 The gate before step 3 and step 4

Do step 3 only when all 4 are true. Post the evidence on the task.

1. Two admins signed in with Google in the last 7 days. ⛔ D278: read
   "with a passkey". The removal also needs Ishaan's yes.
2. `control_audit` holds no `breakglass` record for 7 days.
3. Each script that used the shared key has a deployment key, or is on a list
   that Ishaan read. OPC-ID-2 makes the list from the records.
4. One person did the runbook of §5.4 on the test stack.

### 5.4 The runbook for a lock-out

OPC-ID-2 writes the break-glass runbook in `docs/` and one script for the box. The
script uses the shared key. It can add, promote and reactivate an operator. It
can also suspend a customer and revoke a key, for the hour when Google is down.

| Case | Until OPC-ID-8 | After OPC-ID-8 |
|---|---|---|
| Google sign-in fails for all | Set `OPERATOR_PASSPHRASE_FALLBACK=1` in the deploy config, and release | The script does the urgent act. Nobody signs in until Google is back |
| The last admin left the company | The script adds an admin | The same |
| A wrong setting refuses each person | Unset `OPERATOR_IDENTITY_ENABLED` in the deploy config, and release | Correct the wrong value in the deploy config, and release. The flag stays on |
| The fix must not wait | The staff secret | The rollback that OPC-ID-8 tried one time: the build before it, with the staff secret and the key |

**Change the deploy config, not only the file on the box.** A release writes
the env files again (§2.1). On Aroh, a change of the config needs 3 steps:

1. Set the value in the deploy config, for a merge to `main`.
2. Run `infra.sh configure`. A release alone does not send the settings.
3. Release a commit that is newer than the live one. Then read the flag on the box.

⚠️ **A release of the live commit renders nothing, and it ends green.** Then an
emergency "off" does nothing.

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
| A tier (its models, its goal) | `tier` | The tier alone. `catalog.tier_margin` has no task | AI, Tiers row |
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

**A payment sets no stamp.** The customer pays, and the record is on the order.
So a customer's header still names the last person who changed it by hand. When
a person of the customer made the change, the stamp says "Priya (customer)".

**The stamp.** "Changed by Priya, 3 days ago". One press opens Team, Activity
with a filter on that target. The row shows the old value, the new value and
the reason. A target with no record says "No record before 28 Dec 2026", the
date form of the console. In a table the heading says "Changed by", so a cell
says "Priya, 3 days ago" or "No record". A read that failed says "Not known".

**Activity gets 4 filters:** the person, the customer, the target and the
dates. The filter on the action stays beside them, because a refusal is found
with it. The dates are India days.

---

## 7. The slices

Three rungs (D211). Each rung ends in a demo on production. No slice is only
a setting on Aroh, because a release writes the env files again (§2.1).

⛔ **D278 changes 4 rows of this table.** The flip of OPC-ID-1 and Demo A use
a passkey, and not Google. OPC-ID-7 loses the subject check and the reset of
the Google link. The gate of OPC-ID-8 counts passkeys. The slices OPC-PK-1 to
OPC-PK-4 are in `operator_passkey_signin.md` §14.

**Three slices have a flag:** OPC-ID-1, OPC-ID-6 (with its flip OPC-ID-6f) and
OPC-ID-8. Each flip is a later act, with its own yes.
**The other slices have no flag:** OPC-ID-2, OPC-ID-2b, OPC-ID-3, OPC-ID-4a,
OPC-ID-4b, OPC-ID-5 and OPC-ID-7. They are additive, and they are live at the release after the merge.

| Slice | Task | What a person gets | Tier | Flag | Test | Rollback |
|---|---|---|---|---|---|---|
| **OPC-ID-1** | 6968 | Names on the Aroh console. The deploy config holds each value, a staff-secret sign-in clears an old session, then the settings | HIGH | `OPERATOR_IDENTITY_ENABLED` | The walk of §8.1 on the test stack, then on production | On Aroh: the setting off, `infra.sh configure`, then a release of a newer commit (§5.4) |
| **OPC-ID-2** | 6969 | The alarm, the red line, the limit, the runbook and its script, a record for the bootstrap | HIGH | None. It adds records | `tests/unit/test_operator_breakglass.py` (new), R8 | Revert the pull request |
| **OPC-ID-2b** | 7021 | A limit on a wrong staff secret in the console app, and a log line for it | HIGH | None. It adds a limit | `oc` vitest | Revert the pull request |
| **Demo A** | 6970 | Ishaan signs in with Google. He adds one operator. Activity shows his name | | | A walk on `operator.aroh.si` | |
| **OPC-ID-3** | 6971 | One shape for each record: the migration, `_audit`, `actor_kind`, the purge fix, a record for a role refusal | HIGH | None. Additive | `tests/unit/test_operator_record.py` (new), R8 | The columns can stay empty. Revert the code |
| **OPC-ID-4a** | 6972 | The old value and the new value on the 9 money rows of §4.2 | HIGH | None. Additive | The same file. One case for each row | Revert the pull request |
| **OPC-ID-4b** | 7024 | The gap of the 13 other rows of §4.2, a record for the deployment-key tool, `detail.asked_by`, and a reason field in the dialogs | HIGH | None. Additive | The same file. One case for each row | Revert the pull request |
| **OPC-ID-5** | 6973 | The stamp "last changed by", and the 4 filters of Activity | STANDARD | None. Reads only | `tests/unit/test_operator_activity.py`, and `oc` vitest | Revert the pull request |
| **Demo B** | 6974 | "Who changed the Balanced price?" in 2 presses | | | A walk on `operator.aroh.si` | |
| **OPC-ID-6** | 6975 | The door of the gateway takes a ticket | HIGH | `GATEWAY_OPERATOR_TICKET` | `tests/unit/test_operator_door.py`, R8 | Set the flag to `off` |
| **OPC-ID-6f** | 6976 | The flip of `GATEWAY_OPERATOR_TICKET` to `require` on Aroh (D265 C) | HIGH | The same | 7 days of `report` with no act that lacks a ticket | Set the flag to `report` |
| **OPC-ID-7** | 6977 | A record for a refused sign-in, the subject check, the person's IP, "Reactivate" | HIGH | None | `tests/unit/test_operator_signin.py`, R8 | Revert the pull request |
| **OPC-ID-8** | 6978 | The shared key leaves the console app. The staff secret goes (task 709) | HIGH | `OPERATOR_PASSPHRASE_FALLBACK` off | The gate of §5.3, and `oc/lib/identity.test.ts` | The rollback of §5.4, tried one time on the test stack |
| **Demo C** | 6979 | A test use of the emergency key raises the alarm in 5 minutes | | | A walk on the test stack and on production | |

**Order.** OPC-ID-1 and OPC-ID-2 start at the same time. OPC-ID-3 is next,
and OPC-ID-4a, OPC-ID-4b, OPC-ID-5, OPC-ID-6 and OPC-ID-7 need it. OPC-ID-5 also needs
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
10. The sixth wrong key in a minute answers 429, from any address. A correct
    key still passes. A token of another key scheme does not count.
11. The log message holds the method and the route.
12. The bootstrap writes one record `operator.bootstrap`.
13. The break-glass runbook exists in `docs/`, and one person did each case on the
    test stack.
14. The script adds, promotes and reactivates an operator, suspends a customer
    and revokes a key. Each act writes a `breakglass` record.

**OPC-ID-2b**

14a. The sixth wrong staff secret in a minute answers 429. A correct secret
     still passes.

**OPC-ID-3**

15. The migration adds 3 columns and one index, and old code runs with it.
16. `_audit` refuses a call from an operator route with no `target_kind`.
17. A request with a body field or a header named `actor_kind` changes nothing.
18. A purge keeps the address on each record with `actor_kind` `staff`. It
    removes each address from `actor` on the other rows of that customer, old rows too.
19. A purge leaves no member address in `target_id`, or in a `detail` field that
    §4.1 names.
20. An `editor` who calls an admin route leaves one `refused` record with the
    address and the route.
21. `cc/app_releases.py` writes through `_audit`.

**OPC-ID-4a and OPC-ID-4b**

OPC-ID-4a has 23 and 24, and OPC-ID-4b has 25 and 26. Each half has 22 for its
own rows (§4.2).

22. Each row of the half has a case that reads `detail.old` and `detail.new` from
    a real database. A row with no old value records its named field, and its
    case reads that field. §4.2 lists the eight rows.
23. A price record holds the old price and the new price as numbers.
24. No record holds a field named `key`, `secret` or `token`. No record holds a
    whole key that a person typed in another field (task 7040).
25. A suspend, a resume, a cancel and a mark-deleted with a blank reason or no
    reason answer 400. The request field stays optional, so the answer is not 422.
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
41a. With `off`, the gateway and the console app make no new call.
41b. With `report`, each bad ticket writes one log line with its reason, and
    the act goes on.
41c. A retry after a lost answer never takes back the seat of a member.
41d. A box cannot redeem a ticket for a customer of another box.
41e. The purge of a customer deletes its tickets.
41f. A person with assigned customers cannot ask for another customer, and the
    redeem checks the scope again.

Part A holds 33, 36, 38, 41d and 41e, and the Console half of 32, 34, 35, 37,
39, 41 and 41f. Its fence is `tests/unit/test_operator_ticket.py`. Part B holds
31, 40, 41b and the gateway half of 41a, in
`tests/unit/test_operator_door_ticket.py`. Part C holds 41c and the
rest, in `ticket.routes.test.ts` of the console app and
`tests/unit/test_aroh_operator_ticket_setting.py`.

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

⛔ **History since D278.** On 2026-12-28 this walk gave 2 answers 403 in
`directory` mode, and case 1 passed only in `registry` mode. The walk of the
passkey sign-in is §15.1 of `operator_passkey_signin.md`.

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
uv run pytest tests/unit/test_operator_super_admin.py tests/unit/test_operator_admin.py -q -n 2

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

**The build, 2026-12-28.** Ishaan approved the build of the slices of §7. A
slice with a flag ships dark, and a slice with no flag is additive. §7 names
the two groups. A flag flip, a production act and a role write each need a yes
on the task from the owner of that product.

**The roles.** Ishaan asked for one super admin and for staff assigned to
customers, on both consoles. §11 holds that plan (OPC-ID-9, task 7016).
Section 11.9 records his answer.

### 9.1 The owner-gated steps, and who does each

⛔ **D278: do not do row 1, the Google client.** The operator console has no
Google sign-in. §16 of `operator_passkey_signin.md` lists the gated steps of
the passkey sign-in.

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

---

## 11. Staff roles: the super admin, and staff assigned to customers (OPC-ID-9)

**Status: OPC-ID-9a (task 7017) is BUILT, 2026-12-28, dark behind
`OPERATOR_SUPER_ADMIN`, default off. OPC-ID-9b (task 7018), parts A and B, is BUILT,
2026-12-28, dark behind `OPERATOR_CUSTOMER_SCOPE`, default off. OPC-ID-9c and
Demo D are a plan.**

Plan task **7016**. Ishaan answered §11.9 on 2026-12-28, and D277 holds the answer of
Vijay. §11.2 is the state before OPC-ID-9a.

**Reviewed.** An Opus review of 2026-12-28 found 8 blockers in the first
text. §11.10 lists the repair of each one.

### 11.1 The request, and the reading

Ishaan's words, 2026-12-28:

```text
Staff sign-in build. Yes, this should have roles. Anybody who has access to
the operator console, we should be able to give them in the operator console
itself. There must be one super admin, and then other roles must be given.
Maybe we can assign them to companies. Not all companies assign them,
something like that. Just see how major companies do this. That model we can
use. These changes apply to both Metorite and Aroh.
```

The reading has 3 parts.

1. **Roles are given in the console.** Team, Staff is the one place. No box
   command and no database command gives a role.
2. **One super admin role** sits above the roles of today. Only that role
   gives and takes roles.
3. **A person holds all customers, or only the assigned ones.** "Companies"
   means the customers of the console.

`CC/` is `apps/services/customer_console/customer_console/`. `OC/` is
`workbench/operator_console/src/`. `OIA` is `operator_identity_and_access.md`.

### 11.2 What the code held before OPC-ID-9a

| Thing | Today | Anchor |
|---|---|---|
| The roles | `viewer`, `editor`, `admin`, with ranks 0, 1 and 2 | `CC/operator_roles.py:47` |
| The role of a route | One row of `MATRIX` for each route. A route with no row answers 403 | `CC/operator_roles.py:74`, `:89-326` |
| The column | `operator.role`, with a CHECK of 3 values | `infra/customer_console/009_operator_identity.sql:66-67` |
| Who writes a role | `admin` only: `POST /operators`, `PATCH /operators/{id}` | `CC/main.py:2250`, `:2296` |
| A change of the own role | Refused with 409 | `CC/operators.py:719` |
| The last admin | Refused with 409 | `CC/operators.py:734` |
| The record of a role change | `operator.update` holds `old` and `new`, for the role and the status (OPC-ID-4b, task 7024) | `CC/main.py`, `patch_operator` |
| A staff member and a customer | No link. Each staff member reads each customer | `OIA:351` |
| How a route finds its customer | `_org_id(conn, slug)`. 32 routes go through it. `POST /orgs/provision` does not | `CC/main.py:1420`, `:8320`, `:6164` |
| The screen | Team, Staff: filter, add, change role, deactivate | `OC/app/team/Staff.tsx` |

### 11.3 The model

**Two questions, two mechanisms.** The role answers "which acts". The scope
answers "which customers". The plan adds no third mechanism.

#### The roles

| Role | It may do | New |
|---|---|---|
| `viewer` | Read | No |
| `editor` | The daily changes of `MATRIX` | No |
| `admin` | Each act on a customer, on money and on AI, as `MATRIX` says today | It loses the staff writes |
| `super_admin` | All that an admin does, and the 4 acts of the next list | Yes |

Only a super admin does these acts:

1. Add a person to the staff list.
2. Give or change a role.
3. Take access away, and give it back.
4. Set the customers of a person (§11.4).

`super_admin` is a fourth value of `operator.role` with rank 3. This plan adds
no second role system (`CC/operator_roles.py`, `_RANK`).

**The three staff writes stay at `admin` in `MATRIX`.** Who may write depends on
the flag and on the list. A row at `super_admin` locks each person out while no
super admin exists. So a guard decides inside the transaction, after the lock.

**Each other act stays where `MATRIX` puts it today.** Purge and a large
credit grant stay `admin` acts. A later decision can move one of them.

#### The rules of a role change

| Rule | How the server keeps it |
|---|---|
| Nobody changes the own role or the own access | `guard_not_self` stays. It answers 409 |
| Nobody gives a role above the own role | Only a super admin writes a role, and no role is above it. "The first super admin" below holds the one exception |
| The last active super admin stays, while the flag is on | `guard_last_admin` counts `super_admin` while an active one exists. Else it counts the admins, as before. It answers 409 for a role change, a removal and a deactivation |
| Two changes at the same time do not pass the guard | Each staff write takes one advisory lock, `store.lock_staff_list`, before it reads or counts |
| A writer who lost the role a moment ago writes nothing | `main._staff_writer` reads the writer again after the lock. It answers 403 |
| A super admin holds all customers | The server refuses the scope `assigned` for a super admin with 409 |
| Each change has a record | `operator.update` holds `detail.old` and `detail.new` for the role, the status and the scope |
| A role change is live at once | The server reads the role and the scope from the row on each request |

#### How many super admins

"One super admin" is one role. This plan recommends 2 people in that role
for each console, and at most 3.

- Google, Cloudflare, Salesforce and GitHub each advise 2 or more top admins.
  One person who is ill or who leaves locks the console.
- Google Cloud advises a small, fixed number of emergency users.
- The guard keeps the last one. The second person makes the guard a rare
  case and not the usual state.

`research/operator_signin_2026-12/roles_vendors.md` holds each fact and its page.

#### The first super admin

The bootstrap of today stays as it is: one time, and only for an empty list
(D71.5, `CC/main.py:2017`). This plan adds no second use of
`OPERATOR_BOOTSTRAP_EMAIL`. A standing rule on that setting is a back door.

1. **An empty list.** The bootstrap makes the first row a `super_admin`.
2. **A list with admins and no active super admin.** An admin keeps the staff
   writes of today. An admin also gives the role `super_admin` to one other
   person, with `PATCH`. That person is active and signed in before.
   `POST` with this role answers 409. The record is `operator.first_super_admin`
   in place of `operator.update`, with the same `old` and `new`. The Console
   also writes one log line `operator.first_super_admin` at WARNING.
3. **A list with an active super admin.** Only a super admin writes a staff
   row. An admin gets 403.

Case 2 gives an admin no new power. An admin administers the staff today.
It is the state of the Metorite console on the day of the flip.

#### The flag, and the shared key

`OPERATOR_SUPER_ADMIN` is off by default.

| State | The rule |
|---|---|
| The flag is off | Nobody writes the value `super_admin`: `POST` and `PATCH` answer 400. The bootstrap makes an `admin`, as today. An admin administers the staff, as today |
| The flag is on | The 3 cases above |
| The flag goes on and then off | A `super_admin` row keeps rank 3 and each act of an admin. A named admin may not change that row (403). The shared key may |
| Before the flag goes on | `OPERATOR_PASSPHRASE_FALLBACK` is off (the gate of §5.3). The flip step refuses if it is on |

**The shared key writes no staff row while the flag is on.** This holds in each
of the 3 cases, also with no super admin and on an empty list. The server
answers 403 to each staff write of the actor `breakglass`.

The shared key passes the role check and `guard_not_self`, and an alarm records
a use but does not stop it. So a viewer who knows the key could do this before
the first super admin exists:

1. Make the own row an `admin`, with the shared key.
2. Sign in, and give `super_admin` to a second account.
3. Use that account to give the own row the same role.

With the flag off, the shared key writes each role up to `admin`, as today. It
never opens an old `super_admin` row again (403). The bootstrap of an empty list
is a sign-in and not a use of the key, so it does not change.

**The way back.** Each super admin can lose the account. Then nobody writes a
staff row while the flag is on. The owner of that product turns the flag off.
An admin then adds and changes staff as before. The shared key takes the old
row down, also when it is the only super admin. `docs/operator_break_glass.md`
§4a holds the steps. No agent does them.

🔴 **This is why the last super admin has no guard while the flag is off.** Then
the guard keeps one person who is an admin or a super admin. A guard that kept
the last super admin closes the way back for a stolen account.

**The gate of the flip.** `deploy/gcp/infra.sh` refuses
`AROH_OPERATOR_SUPER_ADMIN=on` without the named sign-in, or with the passphrase
fallback on. Its older check refuses the named sign-in with the fallback off. So
no Aroh box can turn this flag on before OPC-ID-8 (task 6978) changes that
check. The Metorite box has no such check, so its flip step is a person's check.

**The order before the flag goes on.** Do it for each box, in this order:

1. The passkey sign-in and OPC-ID-9c are live on that box. Before OPC-ID-9c, no
   screen offers the role `super_admin`.
2. Two admins have passkeys. They are two different people.
3. Ishaan (Aroh) or the owner (Metorite) says yes to the removal of the
   passphrase.
4. The passphrase fallback goes off.
5. The flip step READS the list of the admins, and compares it with the known
   people. A name that nobody knows stops the flip.
6. The flag goes on, and an admin gives the first `super_admin` at once.

🔴 **Nobody turns the fallback off only to get this flag.** On `aroh-prod-1` the
passphrase is the only rescue today.

**One release knows the rank before a row holds it.** Each exact test of
`admin` changes in OPC-ID-9a, with the flag off, in a release before the
flip. A console app that does not know the role gives it the rank -1
(`OC/lib/memberRemove.ts`, `RANK`). In the Console, `operators.ADMIN_ROLES` is
the one set of the roles that do each act of an admin. The console app knows the
rank and the words of the role. Its picker does not offer the role before
OPC-ID-9c.

**The guards.** They are in `CC/operators.py`: `guard_staff_writer`,
`guard_super_admin_row`, `guard_super_admin_gift` and `guard_last_admin`.
`main._staff_writer` takes the lock and calls the first one. The order of the
locks is the staff list, then the staff row, then the sessions. A sign-in takes
the lock of the list only for the first row of an empty list.

### 11.4 The assignment to customers

Each staff row gets a scope: `all` or `assigned`. The default is `all`, so no
person of today loses a customer.

**OPC-ID-9b is two pull requests, and both are built.** Part A holds the columns, the
table, the flag, the classes, `_org_id`, the two writes and `GET /orgs/scope`. Part B
filters the rows of the lists, and it sets the customer of a refused row.

| Thing | Shape |
|---|---|
| The scope | The column `operator.customer_scope`, text, default `all` (migration `*_operator_customer_scope.sql`) |
| The assigned customers | The table `operator_customer (operator_id, organization_id, added_by, created_at)` |
| Who writes them | Only an active super admin, with `OPERATOR_SUPER_ADMIN` on: `PATCH /operators/{operator_id}/scope`. Else 403. Never the own row (409) |
| A super admin | Holds all customers. `assigned` for a super admin is 409. A person with `assigned` who gets the role `super_admin` is 409 too |
| The record | `operator.scope`, with the old scope and the new scope, and the old list and the new list. The lists hold ids and no names, because no purge reaches a row with no customer |
| The right to read named use | The column `operator.named_usage`, boolean, default false. `PATCH /operators/{operator_id}/named-usage` writes it, with the record `operator.named_usage`. Who may write a staff row may write it, but never the shared key and never the own row |

**The flag `OPERATOR_CUSTOMER_SCOPE`** is `off` (default), `report` or `enforce`.

- `off` changes no answer, and the server reads no scope.
- `report` changes no answer. The server logs `operator.scope_would_refuse` with
  the id of the person, and the id of the customer or the route.
- `enforce` gives the answers of the next table.
- A word that nobody knows means `enforce`. It binds only a person with
  `assigned`, so a typo closes a customer and opens none.

🔴 **No `enforce` before OPC-ID-9c is live.** Six routes of the console app reach
the tenant before the Console checks the customer (see below). Until then the
scope is not a full control.

**The order of the locks.** Each writer takes them in this order:

1. The staff list (`store.lock_staff_list`).
2. The row of the person, `FOR NO KEY UPDATE`.
3. The customers, `FOR SHARE`, by id (`store.lock_customers`).
4. The links, then the record.

`POST /orgs/purge` takes the customer `FOR NO KEY UPDATE` before its first delete, and
`operator_customer` is in `_ORG_PURGE_DELETES`. Without that lock the purge
deletes a link, the write of a scope waits for the link, and the purge then waits
for the customer. That is a deadlock.

🔴 **Never `FOR UPDATE` there.** Many doors hold a row that the purge deletes, such
as a key, a vendor key or a seat. Then they write their record, and its foreign key
takes the customer `FOR KEY SHARE`. `FOR UPDATE` refuses that lock, so the door and
the purge wait for each other. `FOR NO KEY UPDATE` lets the record pass.

**The guard of named use** is `main._require_named_usage`. It answers 403 unless
the person is an admin or has the right, and also holds the customer. It answers
403 to the shared key each time. It reads the scope with the flag off too. No
page uses it before USG-4 (`operator_usage_analytics.md` §6).

The note in `009_operator_identity.sql:20-26` says that a staff table holds no
`organization_id`. The link table is the one exception, and the migration
changes that note. The table is in the Console's own ladder, not in a tenant
database.

#### The server enforces the scope

A screen that hides a customer is not a control. The server does each check.

| Where | The rule for a person with the scope `assigned` |
|---|---|
| A route that names a customer (33 routes: 25 call `_org_id`, and 8 go through `_admin_scheme_for_operator`) | `_org_id` takes the staff identity, and one statement reads the customer and the scope. It answers the same 404 as for an unknown customer. With no staff identity it raises |
| `POST /orgs/provision` | Refused with 403, before any read. Only a person with the scope `all` makes a customer |
| `POST /registry/orgs` and `POST /registry/providers/health` | Only a box may ask. Each staff person gets 400, as today |
| `POST /registry/members/domain-join` (SGN-4b) | Only a box may ask. Each staff person gets 403 before the slug is read |
| `GET /orgs/scope` | The own scope and the own customers. With a customer: 200, or the same 404 |
| `POST /orgs/clean-start` (task 7048) | Refused with 403 before the list is read, for the preview and for the own customer too. It is an act for the whole fleet, so its class is `global`. **Part B:** keep that class, and hide the link and the page from a person with the scope `assigned`. Today the 403 of `GET /orgs` hides them |
| A route with an optional customer, and no customer sent | Refused with 403. The act is for all customers |
| `GET /orgs`, search, the list of own-key credentials | The SQL joins the link table. The list holds only the assigned customers. The list of keys holds no key of the platform |
| `GET /activity` | Only rows of an assigned customer, and the own acts that name no customer. **An act on a customer outside the scope is hidden, also when it is an own act.** With a customer outside: the blank page of an unknown customer. `breakglass_uses_7d` is null |
| `GET /activity/actions` | Only the actions of the rows that the person reads |
| `GET /activity/last` (task 6973) | The newest change of each target that the person reads in Activity. A target of a customer outside is absent, the same as a target with no record |
| `GET /admin/usage/active` (task 7036) and `GET /admin/usage/health` (task 7054) | Each names one customer, so `_org_id` gives the same 404. The three routes of the box beside them refuse each staff person |
| `/admin/usage/orgs`, and `/admin/usage/daily` with or without a customer | The rows, `total`, `silentSlugs` and the `unbilled` totals are over the assigned customers only (`CC/main.py:14456-14506`) |
| Totals over all customers: `/providers/spend`, `/providers/health`, `POST /providers/health/check`, `/catalog/health`, `/credits/check` | Refused with 403 |
| `GET /catalog/models` | The list of models. `tier_margins` and `failovers` are empty, because they are numbers of all customers |
| The 3 `/catalog/*/try` routes, and `GET /apps/connection` | Refused with 403. They use the accounts of the product |
| `GET /operators` | The staff list, with no filter. A row of our staff is no row of a customer. OPC-ID-9c leaves out the customers of another person |
| A write to the catalog, the rates, an app hub or the staff list | Refused with 403. The change touches each customer |
| `GET /admin/usage/status`, `GET /billing/catalog`, `GET /catalog/providers` | Allowed. They hold no word and no number of a customer |
| The own session and the own elevation window | Allowed |
| A typed address of a customer page | The page shows "not found", the same as for no such customer |
| The gateway door | The scope check below. The ticket of §4.3 is not in this slice, because no ticket exists yet. OPC-ID-6 makes a ticket only after `_org_id` passes, and it checks the scope again when the ticket is used |

**The one filter (part B).** `main._held_by` says whose customers a list keeps to, and
`store.customers_held_sql` is the filter. These rules hold for each list:

- EACH statement of the list takes the filter, also the one that counts and the one
  that finds the first date. No list filters in Python.
- The filter is before the limit. So a page is short only at the end, and its cursor
  comes from a row that the person reads.
- The answer has the field `scope` with the word `assigned`. The field is absent for
  each other person, so no answer of today changes.
- The column stays outside the sub-select of the filter. Inside it, a bare name is the
  column of the link table, and the filter is then true for each row.
- A new list of acts uses `store.acts_visible_sql`, which holds the rule of Activity.

**A refused row gets its customer, and only a person who holds that customer reads it.** While the flag is
`enforce`, the writer sets the customer that `main._find_org` found for the act, also a
customer outside the scope. Activity shows that row only to a person whose scope holds
the customer. In `off` and in `report` the row names no customer, as before.

🔴 **The writer never reads the body.** It takes the customer from a box of the request
(`main._refused_customer`). So the row is the same for a real name and a free name.
No record is lost, and no connection waits for a slow client.

**Signs that Postgres cannot hold.** `audit.storable` is the one rule for a NUL and for
half of a surrogate pair. The record keeps a replacement mark in the path and in `why`.
While the flag is `enforce`, such a customer name is a free name. A `reason` or a key
`label` with one gets a 422 in each mode, and before it was a 500 with no record.
The 422 of a body that quotes half of a pair shows the mark, and it leaves one record.

**One rule for a real name and a free name.** The table says who reads the
row of a refused act:

| The refusal | The row holds | The person | A person with all customers |
|---|---|---|---|
| The rank, the scope class, or a check before the lookup | No customer, and the mark `no_name_read` | Reads it, as an own act | Reads it |
| A real customer outside the scope | That customer | Does not read it | Reads it, with the customer |
| A free name | No customer, and no mark | Does not read it | Reads it, with no customer |
| An own customer, refused later | That customer | Reads it | Reads it |

A row from before `enforce` has no mark, so it stays hidden. `POST /orgs/provision` and
`PATCH /operators/{operator_id}/scope` read a slug with no `_find_org`. Their refused rows
get no mark, so they stay hidden for each name.

The own record `operator.scope` stays hidden as well. It holds the ids of customers.

**`GET /orgs` is filtered, and never only opened.** The console app finds the customer
of an act in that list. So the list keeps to the scope of the person, and an act finds
no customer outside it.

**Six console routes reach the tenant before the Console checks the
customer** (`OC/app/api/operator/`):

| Route | What it does first |
|---|---|
| `orgs/rename` | A write to the tenant |
| `forms/find`, `forms/state`, `forms/close` | A read of the tenant |
| `members/make-owner` | A check that returns the members and their roles |
| `provision` | A check that says if a customer or an owner exists |

`POST /registry/resolve` is not the repair: it makes an identity and takes a
seat (`main._resolve_for_operator`). OPC-ID-9b adds one read-only route,
`GET /orgs/scope`, that takes a customer and answers 200 or 404. Each of the
6 routes calls it first. `forms/find` gets only a link, so it checks the
customer that the tenant returns, before it answers, and it gives the same
404. `provision` gets its 403 before the tenant check.

The ticket of §4.3 does not close this path alone. It covers the writes and
not the 4 reads and checks (§4.3). The scope check is the control.

**The shared key has no person.** A session of the shared key has the scope
`all` and the actor `breakglass`. So the scope is a control only where named
sign-in is on (Demo A).

#### What a person with the scope `assigned` sees

| Section | They see |
|---|---|
| Customers | Only the assigned customers. No "New customer" button |
| Money | Totals and rows of the assigned customers. No totals of the vendors |
| AI | The list of models, to read. No write, no test call, no health totals and no totals of all customers |
| Team, Activity | The rows of the assigned customers, and the own acts that name no customer |
| Team, Staff | The staff list, to read, without the customers of other people |

### 11.5 The screens

All of it is in Team, Staff. The plan adds no menu entry. The mock is on task
7016, in both brands.

| Act | Where | Words |
|---|---|---|
| Add a person | One button with a plus icon | "Add person" |
| Give a role | The drawer of the row: 4 choices, each with an icon and one line | "Role" |
| Assign customers | The same drawer: "All customers" or "Only these", with a search | "Customers" |
| Take access away | The same drawer, one red text button | "Take access away" |
| See who changed it | The last line of the drawer, from §6 | "Last changed by" |

The list shows the role with an icon, and "All" or the number of customers.
The own row shows the role as read-only, with one line that says why.

The shared parts of `OC/app/ui` have no role chip, no multi-select and no
customer picker today. OPC-ID-9c adds them to `OC/app/ui`, one time, for both
brands. No part takes a colour outside the tokens.

**Two notes for OPC-ID-9c (task 7019), from the review of OPC-ID-9a.**

- The hint of the role `admin` starts with "Also staff". With the flag on, that
  is wrong while a super admin exists.
- The record of a refused staff write holds the path and the reason. Add the role
  that the person tried to give and the id of the target. Never add the address.

### 11.6 The decisions that this touches

| Decision | State |
|---|---|
| D64.3: "Three roles", and "`admin` is the only role that administers operators" (`OIA:361`) | **Amended by D277, 2026-12-28.** The conflict was a fourth role, and `super_admin` as the administrator of operators |
| D71.6: the security boundary is who may write a staff row, and the spec keeps that write for `admin` (`OIA:358`) | **Amended by D277, 2026-12-28.** The conflict was one word: the writer is now `super_admin`, which is narrower |
| D71.5: the bootstrap is one-time (`OIA:357`) | It stands. The bootstrap changes only the role that it gives |
| D70: Google sign-in and the staff domain | **Amended by D278, for both consoles.** A code by mail and a passkey replace Google, and no staff domain is read. Ishaan decided it for Aroh on 2026-12-28, and Vijay for Metorite on 2026-12-29 |
| D72: the role alone decides, and elevation is off. "Revisit at the first operator who is not an owner" | It stands. Its trigger fires when the first employee gets a row. The owner of D72 decides if elevation goes on again (question 4) |
| D70.2: "This console reaches EVERY customer organization" (`OIA:351`) | **Amended by D277, 2026-12-28.** The conflict was the scope, which narrows it for a person with `assigned` |
| DEF-1: approval by a second admin | Not in this plan. Its default approver, "any other admin", needs a second look after this |

### 11.7 The slices

Each slice is HIGH: identity, a role write and a migration. Each ships dark,
with one code path for both brands. A migration number is taken at build time
(R1).

| Slice | Task | What it does | Flag | Done when |
|---|---|---|---|---|
| OPC-ID-9a | 7017 | The role `super_admin`: the migration of the CHECK, each exact test of `admin` of §11.3, the `MATRIX` rows, the two guards with the lock, the 3 cases of the first super admin, the rule for the shared key, `detail.old` and `detail.new` | `OPERATOR_SUPER_ADMIN`, default off | With the flag on, an admin gets 403 on each staff write. The last super admin gets 409. The shared key gets 403 on a staff write. A role change records the old and the new role. With the flag off, the value `super_admin` gets 400 |
| OPC-ID-9b | 7018 | The scope: the column, the link table, `_org_id` with the staff identity, `GET /orgs/scope`, each row of §11.4, the right `named_usage`. **Both parts are built.** The ticket check moved to OPC-ID-6 | `OPERATOR_CUSTOMER_SCOPE`: `off`, `report`, `enforce` | On a real database, a person with 1 customer gets 404 for each other customer on all 33 routes. No list, total or record holds a word of the other customer |
| OPC-ID-9c | 7019 | The screens of §11.5, the new shared parts, the "not found" page, the 6 console routes that call `GET /orgs/scope` first | The same 2 flags | A walk on the local stack in both brands, with captures. A person with `assigned` types the address of another customer and sees "not found" |
| Demo D | 7020 | The walk on Aroh production with real staff rows | Both flags on, after Ishaan's yes | Ishaan gives a role and 1 customer to a person, and that person sees only that customer |

With `OPERATOR_SUPER_ADMIN` off, an admin administers staff as today. So the
slice merges with no change for a person.

**The fences (R7).**

| Rule | The test |
|---|---|
| Each `MATRIX` row names its scope class: `customer`, `list`, `total`, `global`, `self` or `open` | `tests/unit/test_operator_scope_matrix.py`. A row with no class does not build. A route that takes the slug of a customer, or a list of slugs, and is not `customer`, fails |
| No call of `_org_id` is without the staff identity | The same file, by a read of the syntax tree |
| A person with `assigned` gets 404 on each `customer` row | `tests/unit/test_operator_scope_r8.py`, on a real database (R8). Each row has a probe there, or the test fails. It sends a valid body, so that a 400 or a 422 does not hide the 404 |
| A purge and the write of a scope do not lock each other for ever | The same R8 file, with two real connections |
| The deploy settings refuse `enforce` beside the staff secret | `tests/unit/test_aroh_operator_customer_scope_setting.py` |
| No `list` row returns a word or a figure of another customer, and `total` and `global` answer 403 | The same R8 file. It adds data to other customers, and no byte of a list may change. A source test asks for the filter in each statement |
| Nobody raises the own role, and the last super admin stays | `tests/unit/test_operator_super_admin.py`. It tests the last-admin guard through 2 connections, so that `guard_not_self` does not answer first |
| The shared key writes no staff row while the flag is on | The same file |
| Each writer of a staff row takes the lock, and the staff rows of `MATRIX` stay at `admin` | `tests/unit/test_operator_role_matrix_source.py` |
| The deploy settings refuse the flag beside the staff secret | `tests/unit/test_aroh_operator_super_admin_setting.py` |
| A console route that calls the tenant door calls `GET /orgs/scope` first | `OC/lib/tenantDoor.order.test.ts` |

**The order.** OPC-ID-9a needs OPC-ID-1 (named sign-in). OPC-ID-9b needs
OPC-ID-3, because both change the writer of the record. OPC-ID-9c is after
both. Demo D is after Demo A.

### 11.8 The lock-out cases, and the forged-name cases

| Case | What stops it |
|---|---|
| The only super admin leaves the company | 2 people hold the role. If both are gone, the owner of the product turns the flag off, and an admin adds staff again (§11.3) |
| A super admin lowers the own role by mistake | `guard_not_self`, 409 |
| A super admin removes the other one, and then is the last | Allowed. The guard then keeps that last one |
| The flag goes on at a console that has no super admin | Case 2 of §11.3: an admin gives the first one. The flip step checks the list first |
| Two super admins lower each other at the same time | The advisory lock of §11.3 |
| The flag goes on before the console app knows the role | The release order of §11.3. OPC-ID-9a merges with the flag off, and the flip is a later release |
| An admin gives the own account more customers | Only a super admin writes a scope, and not the own scope |
| A person with `assigned` sends the id of another customer in a request body | `_org_id` checks each customer that a route resolves. The R8 test sends each one |
| A person with `assigned` goes round the Console to the tenant | The 6 routes call `GET /orgs/scope` first. A ticket is checked for scope when it is used |
| A person takes the shared key to get all customers, or to raise the own role | The fallback is off before a flag goes on. The shared key writes no staff row while the flag of the role is on. Each use raises the alarm of §5 |
| An admin makes a super admin before the flag goes on | With the flag off, the value `super_admin` gets 400 |
| A person tries the name of a customer and reads the answer in Activity | The own refused row shows no customer name |
| A removed person keeps an open session | The server reads the row on each request. A deactivation revokes the sessions today (`CC/main.py:2335`) |

### 11.9 The questions for Ishaan

| # | The question | The recommendation |
|---|---|---|
| 1 | Is "one super admin" one person, or one role with 2 people? Who holds it on the Aroh console? | One role, 2 different people. Both rows are `super_admin`, not `admin` |
| 2 | What does only a super admin do? | The 4 staff acts of §11.3. Purge and large credit stay with `admin` for now |
| 3 | What does a person with assigned customers see outside those customers? | Nothing of another customer. No totals over all customers, and no write to the catalog or the rates |
| 4 | D64.3 says 3 roles, D71.6 names `admin` as the writer, and D70.2 says that the console reaches each customer. Vijay decided them. Do we ask Vijay to amend them, and to decide D72 (elevation) for employees? | Yes. The code is the same for both consoles. Vijay turns it on for the Metorite console (tasks 708, 709, 712) |

Four acts need a yes on the task from the owner of that product. They are a
flag flip, a production act, a role write and a real staff row.

**Decided, 2026-12-28.** Ishaan said yes to each of the 4 recommendations
(task 7016). The slices of §11 may be built, and each one ships dark.

- The 2 super admins must be 2 different people. Two logins of one person give
  no protection against a lock-out. Ishaan names the second person before the
  role write.
- The question to Vijay is on task 7016: amend D64.3, D71.6 and D70.2, and
  decide D72. No slice that needs the change merges before his answer.

**Decided by Vijay, 2026-12-28.** He chose "Yes: amend D64.3, D71.6 and D70.2"
on task 7016 (answer `0f1ddde0`). `work_plan.md` §3 holds it as **D277**. So the
three rows "Conflict" of §11.6 are closed. D72 stays open, and elevation stays
off until he decides it.

### 11.10 The repairs after the review

| # | What the review found | The repair |
|---|---|---|
| B1 | `POST /registry/resolve` writes data, and `forms/find` has no customer to send | A read-only `GET /orgs/scope`. `forms/find` checks the returned customer (§11.4) |
| B2 | The ticket does not cover the reads | The scope check is the control. A ticket is checked for scope when it is used |
| B3 | 6 console routes reach the tenant first, not 4 | All 6 are in §11.4, in OPC-ID-9c and in the order test |
| B4 | The shared key gives any role to a person who knows it | The fallback is off before a flag goes on. The shared key writes no staff row while the flag of the role is on |
| B5 | With the flag off, an admin makes or removes a super admin | With the flag off, nobody writes the value |
| B6 | A bootstrap that fires again is a back door, and it does not work in the code | The bootstrap stays one-time. An admin gives the first super admin (§11.3) |
| B7 | The console app and `may_elevate` do not know a fourth role | Each exact test changes in OPC-ID-9a, in a release before the flip |
| B8 | 5 reads show data of all customers | Each one is a row of §11.4. The own refused row shows no customer name |
| S1 to S6 | The guard has no lock. Two fences pass while broken. One route is in 2 rows. 4 routes have no rule. 3 decisions are missed | The lock, the stronger tests, one row for `/admin/usage/daily`, the new rows, and §11.6 |

