# Operator sign-in with a code by mail and a passkey, for both operator consoles

<!-- ste-tier: strict -->

**Status: PLAN, 2026-12-28. Verified against code on 2026-12-28, at `main`
`32b2d9c487`.** Task **7027** (OPC-PK-0), epic 2253.

**OPC-PK-1a is on `main`** (pull request 5305). The board holds the state of each
slice, so read the task and not this line.

**OPC-PK-2a-i: BUILT, 2026-12-29** (task 7029, branch `opc-pk-2a1-7029`). It is
dark. Routes 3 to 6 and migration 053 exist, and no page calls them yet.

**OPC-PK-2a-ii: BUILT, 2026-12-29** (task 7029, branch `opc-pk-2a2-7029`). It is
dark too. Routes 7 to 9 and the rescue act exist. A deactivation and a
reactivation remove each passkey, also with the setting off. It needs no migration.

`operator_identity_and_access.md` §6.1 holds the rule of the door (task 7109).

**OPC-PK-2b-i: BUILT, 2026-12-29** (task 7081, branch `oppasskey`). It is dark.
The sign-in pages call routes 1 to 6. The Account list and the reset are
OPC-PK-2b-ii (§14).

**OPC-PK-2b-ii: BUILT, 2026-12-30** (task 7081, branch `oppasskey5`). It is dark.
Account lists, adds and removes the own passkeys. Team, Staff shows the count and
Reset. The page has no Reactivate act yet, so line 113 comes with that act (task 6977).

**OPC-PK-2c: BUILT, 2026-12-30** (task 7294), dark. Both boxes have a name for
each setting of §5, and no config sets a value. A config with a part missing
does not lock the staff out (§5.4).

**Decided for both consoles (D278).** Ishaan decided it for Aroh on
2026-12-28 (answer 5c963222). Vijay decided it for the Metorite console on
2026-12-29, 01:07 IST (answer a2d462ac). Each code slice serves both consoles.

**The owner gates do not change (§16).** Each flip, OPC-PK-2d, OPC-PK-3a and
OPC-PK-3b stay gated. Vijay turns it on at the Metorite console, and Ishaan
at Aroh.

**One slice is not dark: OPC-PK-1a.** It changes an import of
`packages/acb_auth/acb_auth/email_otp.py`, and that module runs the live
sign-in of the customers on both brands. So OPC-PK-1a must not change its
behaviour.

**A second slice is not dark: OPC-PK-2d.** It adds one header line to the
operator site of both Caddy files. The next release installs the file and
restarts Caddy. So OPC-PK-2d is an owner gate (§16). **The Aroh half: BUILT,
2026-12-30** (task 7042). The Metorite half is open.

Each other slice ships dark, behind `OPERATOR_PASSKEY_SIGNIN`. OPC-PK-2c is
in the deploy path, and it sets no value.

**Reviewed.** Two spec audits of 2026-12-28 said GO-NARROWED. The first had
14 points to repair. The second had 5 points, F1 to F5, and 13 smaller ones.
This text holds the repair of each one.

**This file owns** how a person proves who they are at the operator console.
Its parts are the code by mail, the passkey, the reset and the settings.

- `operator_identity_and_access.md` keeps the staff list, the roles, the
  sessions and the decisions. Its §3a holds the amendment (D278).
- `operator_signin_and_record.md` keeps the record of each act, the shared
  key and the staff roles of D277.
- `operator_console_redesign.md` keeps the Team pages and the look.
- `signin_and_joining.md` keeps the sign-in of a customer. This plan does not
  change it, and Google stays there.

**Intent page:** `research/operator_passkey_2026-12/README.md`.

**Short paths in this file.** `CC/` is
`apps/services/customer_console/customer_console/`. `OC/` is
`workbench/operator_console/src/`.

---

## 1. What Ishaan decided, and the 8 rules

Ishaan, chat, 2026-12-28:

```text
yes, build the email code and passkey sign-in let's build everything that's
required for this. Same on Metorite and Aroh.
```

He said two more things. The operator console has no Google sign-in. No rule
limits the staff to the Dewin domain.

**The cause.** The mail of `dewin.in` is on Microsoft 365. A Google ID token
of a `dewin.in` address has `email_verified` true and no `hd` claim. So the
directory check of D70 can never pass for the staff of Aroh.

**The proof.** A walk on the Aroh test stack on 2026-12-28 gave 2 answers 403
in `directory` mode. Case 1 passed only in `registry` mode.

**The 8 rules.** They bind each slice.

| # | The rule |
|---|---|
| R-1 | An admin adds a person in Team, Staff: any address, one role |
| R-2 | The person types the address and gets a code of 6 digits. An address that is not active staff gets no mail. The page gives the same answer, in the same time |
| R-3 | The first sign-in with a code sets up a passkey before any other page opens. The server enforces it |
| R-4 | A person with a passkey signs in with the passkey. The server refuses a code alone for that person |
| R-5 | A lost device: another admin resets the passkeys in Staff. The reset ends each session of that person. Nobody resets the own passkeys through mail. A person can hold more than one passkey, and can remove one while one stays |
| R-6 | With an empty staff list, only `OPERATOR_BOOTSTRAP_EMAIL` can start, by a code and then a passkey |
| R-7 | The shared passphrase is the emergency way in only. It stays until 2 admins of that box have passkeys. Its removal needs Ishaan's yes |
| R-8 | A deactivation stops the sessions, the codes and the passkeys of that person at once |

### 1.1 Scope

- The sign-in page of the operator console, on both brands.
- The Console routes that send a code, check a code, and set up and check a passkey.
- The reset in Team, Staff, and the list of the person's own passkeys.
- The settings of both programs, in `deploy/gcp` and `deploy/hostinger`.
- The removal of the Google sign-in from the operator console.

### 1.2 Not in scope

| Not in this plan | Why |
|---|---|
| The sign-in of a customer | `signin_and_joining.md` owns it. Google stays there |
| A new role, or the scope of a person | D277, and §11 of `operator_signin_and_record.md` |
| The shape of a record | OPC-ID-3 built it. This plan writes records in that shape |
| The removal of the shared passphrase | OPC-ID-8 (task 6978) owns it. This plan changes its gate (§17) |
| Approval by a second admin (DEF-1) | `operator_identity_and_access.md` §9.1 owns it |
| A passkey for a customer | Nobody asked for it |
| A mail to a person when a passkey changes | Question P-6 of §18 |

---

## 2. What the code holds today

Each row is a read of `main` `32b2d9c487` on 2026-12-28. Check each anchor
again at dispatch.

| Part | What it does today | Anchor |
|---|---|---|
| The staff list | Table `operator`: address, role, status, `directory_subject`, `allowed_methods` | `infra/customer_console/009_operator_identity.sql`, `022_operator_allowed_methods.sql` |
| The session | Token `cc_sess_`, 12 hours, 60 minutes idle. The table keeps a hash only | `CC/operator_sessions.py` |
| The one sign-in route | `POST /operators/session` takes one token and gives a session | `operator_sign_in` in `CC/main.py` |
| The token check | A Supabase access token, or a Google ID token with `OPERATOR_TOKEN_SOURCE=google` | `verify_signin_token` in `CC/operator_signin.py`, `CC/operator_google.py` |
| The 2 modes | `directory` runs checks 1 and 2. `registry` skips them. An unknown value answers 503 | `admission_mode` and `admit` in `CC/operators.py` |
| The mail code of D71.3 | The Console takes a Supabase token whose provider is `email`. Three conditions must hold | `accepted_methods`, `email_otp_allowed`, `row_methods` in `CC/operators.py` |
| The first admin | One time, on an empty list. In `registry` mode only `OPERATOR_BOOTSTRAP_EMAIL` | `bootstrap_allowed` and `bootstrap` in `CC/operators.py` |
| A deactivation | Ends each session of the person in the same transaction | `operator_sessions_revoke_all` in `CC/store.py`, called from `CC/main.py` |
| The shared key | Each use writes a record. Wrong keys have a limit | `CC/operator_breakglass.py` |
| The rescue script | Adds, promotes and reactivates a person with the shared key | `CC/operator_rescue.py`, `docs/operator_break_glass.md` |
| The login page | A Google or Supabase button, a mail form for Supabase, and the passphrase form | `OC/app/login/page.tsx`, `EmailCodeForm.tsx`, `InterimForm.tsx` |
| The Google routes | Start and callback of the Google OAuth flow | `OC/app/api/operator/google/`, `OC/lib/googleSignin.ts` |
| The session cookie | `operator_session`, `httpOnly`, `secure`, `sameSite` lax | `OC/lib/sessionCookie.ts`, `OC/lib/identity.ts` |
| The two switches | `OPERATOR_IDENTITY_ENABLED` and `OPERATOR_PASSPHRASE_FALLBACK` | `OC/lib/identity.ts` |
| The button switch | `OPERATOR_DIRECTORY_SIGNIN` is a live setting. It hides the provider button of the login page. OPC-PK-3b removes it | `OC/lib/otp.ts` |
| The staff statuses | `active`, `suspended` and `deactivated`. Only `active` admits a person | `infra/customer_console/009_operator_identity.sql` |
| "Signed in" on a Staff row | `has_signed_in` is true when `directory_subject` has a value | `operator_list` in `CC/store.py`, `OC/lib/staffList.ts` |
| The parity test | A file that reads the brand is on a list. The login page and `SignIn.tsx` are on it | `OC/lib/parity.test.ts` |

### 2.1 The mail code of D71.3, as built

1. The browser calls Supabase directly: `/auth/v1/otp`, then `/auth/v1/verify` (`OC/lib/otp.ts`).
2. Supabase makes the code, sends the mail and checks the code. The Console does none of the three.
3. The page posts the Supabase access token to `POST /operators/session`.
4. The Console asks Supabase who holds the token, and reads the provider `email` (`extract_identity`).
5. `admit` passes only in `registry` mode, with `OPERATOR_ALLOW_EMAIL_OTP` on, for a row that permits `email`.

So this path needs a Supabase project. Aroh has none. With the token source
`google`, the console app answers 400 to each such token.

### 2.2 Three facts that change the build

**The Console cannot use `acb_auth.email_otp`.** That module opens the tenant
database through `acb_common.db.get_session_factory`. It writes the tenant
table `auth_email_otp_token`. The Console has its own database and its own
engine (`apps/AGENTS.md`, `tests/unit/test_db_engine_seam.py`).

**The import is not declared, and not fenced.** The Console's
`pyproject.toml` lists `acb-common` and not `acb-auth`. No test forbids the
import today. §8.1 plans one shared seam for the rules.

**The Console sends no mail today.** The one mail seam is in the customer
app: `workbench/control_plane/src/lib/mailTransport.ts`, with `MAIL_TRANSPORT`
`resend` or `smtp`. The operator console app cannot import it. §8.2 plans the
sender of the Console.

**The bootstrap reads the staff domain.** `bootstrap` in `CC/operators.py`
calls `staff_directory_id` and `staff_domains`, in each mode. With passkey
sign-in on, those two settings have no value. So OPC-PK-1b changes that
function for this mode only.

---

## 3. The flows

### 3.1 The states of a person

A person is in one of 3 states. The Console computes the state from the
tables. No column holds it.

| State | When | What admits the person |
|---|---|---|
| `no_passkey` | The person has no live passkey, and no admin reset one | A code, only while the set-up window is open |
| `has_passkey` | The person has 1 to 5 live passkeys | A passkey only |
| `reset` | An admin reset the passkeys, and the person made no new one | A code, only while the set-up window is open |

**The set-up window.** A code works only for 72 hours after an admin adds the
person or resets the passkeys. The column `operator.setup_open_until` holds the
end. After it, an admin presses Reset again. §18 choices C-4 and C-25 give
the reasons.

**What opens the window (M6 of the audit).** Three events open it, and no
other event does.

1. The INSERT of a new staff row. A repeat "Add" that answers 200 and writes no row opens nothing.
2. A reset (route 9).
3. A reactivation: a change of the status from not `active` to `active`. A PATCH that leaves the status `active` opens nothing.

**An INSERT opens the window also with the setting off (F2 of the second
audit).** The window is data of the staff row, and not a part of the
sign-in. So a person whom an admin adds before the flip can use a code after
the flip, for 72 hours. §13.3 uses this fact.

**The window is 72 hours, and it is a constant.** `SETUP_WINDOW_HOURS` is in
`CC/operator_code.py`. No setting holds it, so no 503 rule exists for it. A
change of the number is a change of the code, with a review.

**Each status that is not `active` acts as a deactivation.** `suspended` and
`deactivated` both run §3.6. The PATCH takes the lock on the staff row before
it reads the old status.

**What closes the window.** The first passkey closes it. A deactivation
closes it. The total limit of wrong tries closes it (§8.3). The count of
that limit starts at `setup_opened_at`. So a wrong try of before the window
does not count in it.

| From | Event | To |
|---|---|---|
| (no row) | An admin adds the person | `no_passkey`, window open |
| (empty list) | The bootstrap address gives a correct code | `no_passkey`, window open, role `admin` |
| `no_passkey` or `reset` | The person sets up the first passkey | `has_passkey`. The window closes |
| `has_passkey` | The person adds or removes a passkey, and one stays | `has_passkey` |
| `has_passkey` | Another admin resets the passkeys | `reset`, window open, each session ended |
| `no_passkey` or `reset` | Another admin resets again | The same state, with a new window |
| Each state | An admin deactivates the person | Inactive: no passkey, no code, no session |
| Inactive | An admin reactivates the person | `reset`, window open |

### 3.2 A new person

1. An admin adds the address and the role in Team, Staff. The window opens.
2. The person opens the sign-in page and types the address.
3. The Console sends a code of 6 digits to that address.
4. The person types the code. The Console gives a set-up ticket, and no session.
5. The page opens the passkey step. No other page opens with a ticket.
6. The browser makes a passkey. The Console checks it and stores its public key.
7. The Console gives the session in the same step. The console opens.

### 3.3 A person who comes back

1. The person presses **Sign in with a passkey**.
2. The browser shows the passkeys of this console. The person approves with a finger, a face or a PIN.
3. The Console checks the answer and gives a session.

The person types no address. So this step shows nobody who is staff.

### 3.4 A lost device

1. The person tells another admin, outside the console.
2. That admin opens Team, Staff, and presses Reset on the row. A reason is necessary.
3. The Console removes each passkey of the person and ends each session.
4. The window opens for 72 hours. The person signs in with a code and sets up a new passkey.

An admin cannot reset the own row. The Console answers 409.

**The reset is one transaction, on a locked row.** It takes `SELECT ... FOR
NO KEY UPDATE` on the `operator` row. Then it removes each passkey and ends
each session. It also consumes each open code, each ticket and each challenge
of that person.

**Each route that changes a person takes the same lock first.** Routes 2, 3,
4, 6, 8 and 9 and the PATCH of a staff row lock the `operator` row before
they read it. So a sign-in that races a reset either ends before it, or sees
it. A stranger has no row, and the same statement locks nothing.

**One lock order, for each route (S2 of the second audit).** A route takes
only the locks that it needs, and always in this order:

1. The advisory lock on the address. Only routes 1 and 2 take it.
2. The advisory lock on the staff list.
3. The `operator` row.
4. The sessions of the person.
5. The passkeys.
6. The codes.
7. The tickets.
8. The challenges.

**The staff-list lock comes from task 7017.** The lock is `store.lock_staff_list(conn)`. It is one advisory lock on the
staff list, and it lasts for the transaction.
Each staff write calls it first, through `main._staff_writer(conn, staff)`.
Pull request 5307 holds it, and it merges before OPC-PK-1b.

- A staff write never takes an address lock. The staff writes are POST, PATCH, the rescue `add` and the reset.
- A sign-in route never takes the staff-list lock. One exception: the bootstrap that makes the first row on an empty list.
- That bootstrap takes the address lock first. Its code rows have a NULL person id then.
- OPC-PK-1b marks the 4 call places with a `STAFF-LIST LOCK` comment. It calls the function at its rebase on task 7017.

**The lock of the `operator` row is `FOR NO KEY UPDATE`.** The sign-in and
the PATCH use that form. No statement of this feature changes `id` or
`email`, so the weaker lock is enough. A row that points to the person does
not wait.

A reset does not take the address lock: it starts at the staff-list lock. The
DELETE of old rows uses `FOR UPDATE SKIP LOCKED`, so it waits for no route.
The test is PK `test_each_route_takes_its_locks_in_one_order`. It reads the
statements of each route with the recorder of §10.

### 3.5 The first admin

1. The staff list is empty. `OPERATOR_BOOTSTRAP_EMAIL` holds one address.
2. That person types the address. The Console sends a code to it, and to no other address.
3. A correct code makes the admin row, one time, and gives a set-up ticket.
4. The person sets up a passkey, and then adds a second admin on the same day.

When the list holds a row, in any status, the setting does nothing more.

**Nobody else makes the first row (R-6).** With the setting on and an empty
list, `POST /operators` answers 409, also for the shared key. The `add` act
of the rescue script answers the same. So only the bootstrap address starts
an empty list. Question P-9 asks Ishaan about a named exception.

**The 409 holds only with the setting on.** With the setting off, `POST
/operators` and the rescue `add` work as today, also on an empty list.

**The guesses on the bootstrap address have a total limit** (§8.3). After 20
wrong tries in 72 hours, the Console refuses each try for that address.

**A code of before the present window does not count.** The Console refuses
a code whose send is older than `setup_opened_at` of the row. So a code
that a person got before a reset, or before a second bootstrap, opens nothing.

**A stranger can use that limit against the first admin.** The stranger
asks for codes for the bootstrap address, and sends 20 wrong tries in each 72
hours. Then the first admin never starts. §13.3 has the 2 ways out, in the
row "No first admin can start". Each way is an owner act on a box.

### 3.6 A deactivation

One transaction does 4 things for that person:

1. It ends each session.
2. It removes each passkey.
3. It closes the window.
4. It consumes each open code, each ticket and each challenge.

It takes the lock on the staff row first, as the reset does.

**A deactivation ends the codes of the canonical address.** It consumes each
code row with the hash of that address, also a row with no person id. So a
code of the bootstrap, or of the time before the row, does not stay live.

**A reactivation runs steps 1, 2 and 4 again, and opens a new window.** So a
call in flight at the deactivation leaves nothing. A row of before OPC-PK-2a-ii
can hold a live passkey, and it goes too. OPC-PK-2a-ii builds it. Pull request
5326, of another lane, ends the sessions at the same place. The one that merges
second keeps one call.

**The person starts again with a code and a new passkey (P-18, settled for the build).** The
code goes to the person who holds the address now, and that person gets the old
role. So the dialog of a reactivation says "Only for the same person".

### 3.7 The emergency way in

The shared passphrase and the shared key stay as they are (R-7). Each use
writes a `breakglass` record and raises the alarm of OPC-ID-2.

**A box that has staff rows before the flip.** Those rows have no window. A
person with the passphrase presses Reset on each row, with a reason. The
rescue script gets the same act, for a box with no passphrase in the app.

---

## 4. The routes

Each route is new, in `CC/main.py`. Declare each one before
`/operators/{operator_id}`, as the file's own note says.

With the setting off, each route of this section answers 404. With an unknown
or incomplete setting, each one answers 503 (§5).

| # | Route | Who calls | Request | Answer |
|---|---|---|---|---|
| 1 | `POST /operators/signin/code` | Anybody | `{email, flow}` | 202 `{"ok": true}` |
| 2 | `POST /operators/signin/code/verify` | Anybody | `{email, code, flow}` | 200 `{setup_token, expires_at}` |
| 3 | `POST /operators/signin/passkey/register/options` | A set-up ticket, or a session of at most 10 minutes | none | 200, the creation options of WebAuthn |
| 4 | `POST /operators/signin/passkey/register/verify` | The same | `{credential, label}` | 200, the session body with a ticket. 200 `{passkey}` with a session |
| 5 | `POST /operators/signin/passkey/options` | Anybody | none | 200 `{flow, options}` |
| 6 | `POST /operators/signin/passkey/verify` | Anybody | `{flow, credential}` | 200, the session body |
| 7 | `GET /operators/me/passkeys` | A session | none | 200, a list: id, label, made, last used |
| 8 | `DELETE /operators/me/passkeys/{passkey_id}` | A session of at most 10 minutes | none | 200 `{removed: true}` |
| 9 | `POST /operators/{operator_id}/passkeys/reset` | A session with the staff-write role | `{reason}` | 200 `{removed, sessions_ended, setup_open_until}` |

**The session body** is the body of `POST /operators/session` today: `token`,
`expires_at` and `operator`.

### 4.1 The refusals

| Route | Status | When |
|---|---|---|
| 1 | 202 | Each address with a correct form, staff or not |
| 1 | 429 | The fourth send for one address in one hour, staff or not. Also the limit of the client address, and the box limit (§8.3) |
| 1, 2 | 422 | The body has no address, or the address has no `@` sign. One fixed body, which repeats no field |
| 1, 2 | 422 | The body is not JSON. This answer comes before the settings and the limits. It counts in no limit and reads no row |
| 1, 2 | The fixed answer | The body is over the size bound, has deep JSON, a huge number, or a byte that is not UTF-8 |
| 2 | 401 `not accepted` | A `flow` or a `code` of the correct type and a wrong form. It is a refused try |
| 1, 2 | 503 | A fault of the database. One fixed body. The log holds the class name of the error only |
| 2 | 401 `not accepted` | A wrong code, an old code, a used code, an address that is not staff, a person with a passkey, a closed window |
| 2 | 401 `not accepted` | Another flow id than that of the send, or no flow id. This try counts in no limit of the address |
| 2 | 401 `not accepted` | Each try after the total limit of §8.3, for each address. The total limit never answers 429 |
| 2 | 429 | The sixth try for one address in 10 minutes, staff or not. No other rule of the address answers 429 |
| 2 | 429 | The limit of the client address, and the box limit (§8.3) |
| 7, 8 | 409 | The caller is the shared key. It has no person, as `operator_sign_out` answers today |
| 3, 4 | 401 | No ticket and no session, an old ticket, a used ticket, a session older than 10 minutes |
| 3, 4 | 401 | A ticket of a person who has a live passkey, is not active, or has a closed window |
| 3, 4 | 409 | The person holds 5 passkeys. Route 4 answers it when the fifth one came after route 3 |
| 4 | 401 `not accepted` | The library refuses the answer, or the challenge is old, used or of another flow. Also a challenge that another ticket or another session asked for |
| 4 | 401 `not accepted` | The new public key does not load, or §11.1 does not permit it, or somebody has the credential id already. The ticket stays good |
| 5, 6 | 429 | The limit of the client address, or the box limit (§8.3) |
| 6 | 401 `not accepted` | An unknown passkey, a removed passkey, an inactive person, a refused answer, an old or used challenge, a user handle that is not the person's |
| 8 | 409 | The passkey is the last one of the person |
| 8 | 404 | The passkey is not of this person |
| 8 | 401 `not accepted` | The session is older than 10 minutes, and it stays good for each other route. The same answer comes when the session ended during the wait |
| 9 | 409 | The row is the admin's own row, or the row is not `active` |
| 9 | 404 | No row has that id |
| 9 | 400 | The reason is blank, or the JSON object has no `reason` |
| 9 | 422 | No body, a body that is not a JSON object, a body over the size limit, or a reason that is no text or is over 500 characters |
| 9 | 403 | The role does not permit a staff write |
| 9, and each staff write | 401 `Unauthorized` | The session of the caller ended while the call waited for the staff list |

**One body for each refusal of routes 2, 4 and 6.** The body never says which
check failed. The log and the record say it (§7).

**The body of routes 1 and 2 has a small size bound.** The plan is 4 KiB, and
the builder of OPC-PK-1b chooses the number. The route checks the size
before it parses the JSON. A body over the bound gets the fixed answer. Deep
JSON, a huge number and a byte that is not UTF-8 get it too. OPC-PK-1b
reports the exact status of each case.

**Which try counts (F3 of the second audit).** Route 2 looks for a send of
that address with the same flow id, in the last 72 hours.

1. No such send: the answer is 401. The try counts in neither the 5 nor the 20, and it writes no row.
2. Such a send, and its code is live: the try counts on the row of that send.
3. Such a send, and its code is not live: route 2 writes one row of the kind `try`. Its hash matches no code.

A stranger's address has a send row too (§10). So the count of tries, and the
429, are the same for each address. The limit of the client address counts
each call, of each case.

**Why a wrong flow id counts for nothing.** A stranger with no send cannot
then use the 5 tries, or the 20, of a person. The stranger still meets the
limit of the own client address.

**A ticket enrols one passkey, one time (M4 of the audit).** Routes 3 and 4
with a ticket read the person again, on the locked row. The first passkey
consumes each code, each ticket and each registration challenge of that
person, in the same transaction. So the next open ticket enrols nothing.

**Route 6 compares the user handle.** The answer of the authenticator holds
a user handle. Route 6 refuses an answer whose handle is not
`passkey_user_handle` of the owner of the passkey.

**The mail goes to the address of the staff row.** The Console never sends
to the text that a person typed.

### 4.2 The old route

With the setting on, `POST /operators/session` answers 403 to each token. So a
Supabase token or a Google token cannot go round the passkey (R-3, R-4). With
the setting off, the route works as today.

**The 403 has its own word.** The body says `signin_moved`. An old tab that
posts a token then shows "Sign-in changed. Load this page again.", and not the
text for a person with no staff row.

**A session of before the flip ends at the flip (M7 of the audit).** With the
setting on, `_staff_session` in `CC/auth.py` refuses a session whose
`auth_method` is empty. So a session that Google or Supabase made does not
live for 12 more hours. OPC-PK-2a-i builds it, with the column.

**`_staff_session` reads only the word of the setting (S11 of the second
audit).** It does not read the parts of §5.1.

| The word | A session with an empty `auth_method` | A session that a passkey made |
|---|---|---|
| Not set, or `off` | Valid, as today | Valid (§13.3) |
| `on`, complete or not | 401 | Valid |
| Each other word | 401 | Valid |

So a missing mail key stops each new sign-in with 503, and it ends no
session of a person who has a passkey. With a wrong word, a session of
Google or Supabase stays refused. The tests are PK
`test_an_incomplete_setting_refuses_a_session_of_before_the_flip` and
`test_an_incomplete_setting_keeps_a_passkey_session`.

### 4.3 The role of route 9

Route 9 is a staff write. It takes the role that a staff write takes on that
box. That role is `admin`. With `OPERATOR_SUPER_ADMIN` on, it is `super_admin`,
and the shared key resets nobody (task 7017). With the flag off, only a super
admin or the shared key resets the row of a super admin. The guard of the last admin does not
apply: a reset changes no role and no status.

Route 9 gets a row in `MATRIX` of `CC/operator_roles.py`, because the door refuses
a route with no row. Routes 7 and 8 take each role, because they touch only
the person's own passkeys. They get rows in `MATRIX` too.

**Each row of `MATRIX` gets a scope class (task 7018, another lane).** That
lane gives each row a scope class, with no default.

- Each passkey row and each session row of OPC-PK-2a-i and OPC-PK-2a-ii takes the class `self`.
- Route 9 resets the passkeys of another person. It takes the class that task 7018 gives to a staff write.
- Routes 1 and 2 are open sign-in routes. They have no row, so they have no class.

**Routes 1, 2, 5 and 6 take no session.** They are doors, as `POST
/operators/session` is today, so `MATRIX` has no row for them. Routes 3 and 4
check the ticket or the session themselves, and they refuse the shared key.

**Routes 7 and 8 answer 409 to the shared key (S10 of the second audit).**
The shared key is no person, so it has no passkeys of its own.
`operator_sign_out` in `CC/main.py` answers 409 for the same reason. The
test is PK `test_the_shared_key_gets_409_on_the_own_passkey_routes`.

**`names_another_scheme` in `CC/keys.py` learns the prefix `cc_setup_`.** A
ticket can reach a route of the shared key. The route then answers 401, as
for another scheme. The ticket does not count as a wrong key of OPC-ID-2.

**The shared key and route 9.** The shared key can call route 9, and the use
writes a `breakglass` record. That is the way out when each admin lost the
device. OPC-ID-9a decides if the key keeps this act while a super admin exists.

### 4.4 The routes of the console app

The console app gets one route for each of routes 1 to 9, under
`OC/app/api/operator/signin/` and `OC/app/api/operator/passkeys/`. Each one
calls the Console and decides nothing.

- The set-up ticket lives in an `httpOnly` cookie, `__Host-operator_setup`, for 10 minutes. The page script never reads it.
- A second `httpOnly` cookie holds the address of the ticket, for the same time. The passkey step shows it, so a second person at the same desk sees whose account it is.
- Each cookie of the sign-in steps has the prefix `__Host-`, so no other host of the domain can plant one.
- After a correct code, the app revokes the old session of the browser and drops its cookie.
- The flow id of routes 5 and 6 lives in an `httpOnly` cookie too.
- The app makes a random flow id for the code step, in an `httpOnly` cookie. It sends the id with routes 1 and 2.
- The app sends the client address to the Console in the header `X-Operator-Client-IP`. It reads the address only from `X-Real-IP` (§8.3).
- The app builds the headers of its call from nothing. So an `X-Operator-Client-IP` or an `X-Forwarded-For` that a request brings never goes on.
- When the setting of the app is not off, the 2 Google routes send the person to the sign-in page. The word of the Console does not change that.
- Each sign-in route refuses a request with the `Origin` of another site, or with a `Sec-Fetch-Site` that is not `same-origin`.
- Each other write of the console app comes from a page of the app. `OC/proxy.ts` checks it before a route runs. Fence: `ownPages.test.ts`.
- Of a refusal of the Console, only the status and the name of a missing setting reach the page.
- After route 4 or route 6, the app writes the session cookie with `writeOperatorSession`, as today.
- The gate of `OC/lib/route.ts` opens only the passkey step for a ticket. The Console is the control: a ticket is not a session.

---

## 5. The settings, and the 503 rules

**One setting turns it on: `OPERATOR_PASSKEY_SIGNIN`.** Both programs read
it. The default is off.

| Value | The Console | The console app |
|---|---|---|
| Not set, or `off` | The routes of §4 answer 404. The old route works as today | The page of today |
| `on`, and each part below is there | The routes of §4 work. The old route answers 403 | The new sign-in page |
| `on`, and a part has no value or a wrong value | Each route of §4 and the old route answer 503. The body names the setting, and never a value | The page says that sign-in is not configured |
| Each other word | 503, as above | The same |

### 5.1 The parts of the Console

| Setting | What it holds | 503 when |
|---|---|---|
| `OPERATOR_ADMISSION_MODE` | `registry` | It is `directory`, or not set |
| `OPERATOR_CONSOLE_ORIGIN` | The exact origin of the console, such as `https://operator.aroh.si` | It is not set, has a path, or is not `https`. The host `localhost` can use `http` |
| `OPERATOR_SIGNIN_BRAND_NAME` | The name that the passkey prompt and the mail show | It is not set |
| `OPERATOR_CODE_SECRET` | The secret key of the code hash, 32 characters or more | It is not set, or it is too short |
| `OPERATOR_MAIL_TRANSPORT` | `resend` or `smtp` | It is not set, or it is another word |
| `OPERATOR_MAIL_FROM` | One sender address | It is not set, or it is not one address |
| `OPERATOR_MAIL_RESEND_KEY` | The key, for `resend`. It is the Resend key that the box has already (§5.4). No new key is made | The transport is `resend` and the key is not set |
| `OPERATOR_MAIL_SMTP_HOST`, `OPERATOR_MAIL_SMTP_PORT` | The relay, for `smtp` | The transport is `smtp` and one of them is not set |
| `OPERATOR_ALLOW_EMAIL_OTP` | Not set | It is on. Two code systems on one box is an error |
| `OPERATOR_BOOTSTRAP_EMAIL` | The first admin | Never. With no value, nobody starts an empty list |

With the setting on, the Console does not read `OPERATOR_STAFF_DOMAINS`,
`OPERATOR_GOOGLE_HD`, `OPERATOR_SIGNIN_PROVIDER` or `OPERATOR_TOKEN_SOURCE`.

**No setting holds the RP ID (M11 of the audit).** The Console computes it:
the RP ID is the host of `OPERATOR_CONSOLE_ORIGIN`. So the two cannot differ.

### 5.2 The parts of the console app

| Setting | What it holds |
|---|---|
| `OPERATOR_PASSKEY_SIGNIN` | The same value as the Console |
| `OPERATOR_IDENTITY_ENABLED` | `1`. With passkey sign-in on and this off, the page says that sign-in is not configured |
| `OPERATOR_CONSOLE_ORIGIN` | The same origin as the Console |
| `OPERATOR_PASSPHRASE_FALLBACK` | `1` until OPC-ID-8 (R-7) |

### 5.3 The values of each box

| Box | Origin | RP ID | Sender | First admin |
|---|---|---|---|---|
| Aroh production | `https://operator.aroh.si` | `operator.aroh.si` | Question P-2 | `vijay.v@dewin.in`, as task 6967 records. Question P-4 |
| Aroh test stack | The `OPERATOR_URL` that `render_env.sh` makes | The host of that address | Question P-2 | Ishaan names it |
| Metorite production | `https://operator.metorite.com` | `operator.metorite.com` | Vijay's choice | Vijay's choice |
| A local stack | `http://localhost:` and port 3450 plus the slot | `localhost` | `signin@example.com`, to a local file | `admin@example.com` |

**The RP ID is the full host of the console, computed from the origin.** A
passkey of the operator console then works on no other host of the domain.
§18 choice C-2.

**The test stack needs a fixed host and a real certificate.** Its host comes
from the external IP today. With `aroh-tls=internal`, the browser warns about
the certificate, and WebAuthn does not run on such a page. So the walk needs
`aroh-tls=acme` and a host that does not change. OPC-PK-4 does it, after
Ishaan's answer to question P-10.

### 5.4 Where each value comes from

- **Aroh.** Each value is one `AROH_OPERATOR_*` setting of the deploy config, but not the origin and not the 2 secrets. `operator_setting` in `deploy/gcp/render_env.sh` renders it into the env templates.
- **The origin has no setting.** Both programs get `OPERATOR_URL`, which the render makes from the base host of the box.
- **The patterns.** `infra.sh` and `render_env.sh` hold the same patterns. The Console accepts each value that they accept. A test sends the same values to all three.
- **The check of `render_env.sh`.** It looks at the passkey sign-in first. The sign-in stays on only with the named sign-in, the fallback, the mode `registry` and each part of §5.1. A blank first admin is legal, and it gets a note.
- **With a part missing**, the render writes the passkey setting blank. It prints one line that names each part and no value. The Google check then runs as before, and it turns the named sign-in off when a Google part is missing. The passphrase opens the console.
- **A secret that the render cannot read.** With the passkey sign-in on, HTTP 400, 403 or 404 means that the secret is missing. After each other answer, the render reads again, 3 times in all. Then it stops, and a release keeps the live release. So a failed read does not turn the sign-in off. A `redeploy` with a new commit is different: a stop there needs a second run.
- **With the passkey sign-in on**, the Google check does not run. The Google parts can stay in the config.
- **An unknown word or a wrong value stops the render.** `infra.sh configure` refuses it before that.
- **The checks of `infra.sh`.** With passkey sign-in `on`, it refuses a config with a part missing. It needs no Google part, and it takes a first admin of any domain. It cannot read the 2 secrets, so the render checks them.
- **A first admin outside the staff domains.** `infra.sh` refuses it only while the Google sign-in is on. So the way back of §13.3 passes.
- **The store secrets.** The secret list of `infra.sh` names `operator-code-secret`. `infra.sh` never makes its value: a person adds it (§16). §16 gives its form. The render writes it with the sign-in off too, because a deactivation reads it. OPC-PK-3a removes the 2 Google names.
- **The mail key is the Resend key of the box (Ishaan, answer 3453b81c, §18.4).** The secret `resend-api-key` is in the list of `infra.sh` already, and it feeds the customer app. The render writes the same secret into the env of the Console, as `OPERATOR_MAIL_RESEND_KEY`. It does so only while the passkey sign-in is on and the transport is `resend`. It makes no new secret.
- **Metorite.** `deploy/hostinger/customer_console.env.example` and `operator_console.env.example` name each value. No script checks the files of that box, so a person reads both before a restart.
- **The client address.** OPC-PK-2d adds `header_up X-Real-IP {remote_host}` to the operator site of both Caddy files (§8.3). It is an owner gate (§16).
- **The local stack.** `scripts/dev_up.sh --operator` gives each value of §5 for `localhost`, on a port of the worktree. It starts the console only, with a file for its mail. A plain start does not start it.

---

## 6. The tables and the migrations

Each migration is in the Console ladder, `infra/customer_console/`. The
highest file on `main` is 047 on 2026-12-28. Each slice takes the next free
number at build time (R1). Each change only adds (R6).

**The numbers, on 2026-12-29.** Check each one again at merge.

| Number | Who holds it |
|---|---|
| 048 | Task 7017, another lane |
| 049 | Task 7018, another lane |
| 050 | Migration A. OPC-PK-1b built it |
| 051 | USG-3, another lane |
| 052 | Task 7048, another lane |
| 053 | Migration B, in OPC-PK-2a-i |

**The ladder runs each file again at each deploy.** So each statement uses
`IF NOT EXISTS`, and a guarded block adds each `CHECK` (`apps/AGENTS.md`).

### 6.1 Migration A, in OPC-PK-1b

| Table or column | Columns | Notes |
|---|---|---|
| `operator_signin_code` (new) | `id`, `kind`, `address_hash`, `operator_id` (can be empty), `salt`, `code_hash`, `flow_hash`, `expires_at`, `consumed_at`, `tries`, `last_try_at`, `created_at` | One row for each send, for staff and for a stranger. A stranger's row has no `operator_id`, and its hash matches no code |
| `operator_setup_ticket` (new) | `id`, `operator_id`, `prefix`, `key_hash`, `expires_at`, `consumed_at`, `created_at` | The ticket has its own prefix, `cc_setup_`. `CC/keys.py` makes the hash, as for a session |
| `operator.setup_open_until` (new column) | A time, can be empty | Empty means a closed window. Each old row starts closed |
| `operator.setup_opened_at` (new column) | A time, can be empty | The start of the window. The total limit of §8.3 counts from it |

**`address_hash`** is an HMAC of the address in its one form, with
`OPERATOR_CODE_SECRET`. So the table holds no address of a stranger.

**`kind` tells a send from a try (S6 of the second audit).** It holds `send`
or `try`, with a CHECK. Route 1 writes `send` rows. Route 2 writes a `try`
row only in case 3 of §4.1.

The limit of 3 sends counts only `send` rows. The limits of tries add `tries`
of both kinds. The test is CODE
`test_a_try_row_does_not_use_the_limit_of_sends`.

**A request removes old rows (M13 of the audit).** The Console has no
scheduler. So the background task of route 1 deletes the old rows of
`operator_signin_code` and `operator_setup_ticket`, at most one time in 10
minutes. OPC-PK-1b builds it. The background task of route 5 does the same
for `operator_webauthn_challenge`, and OPC-PK-2a-i builds it. Each DELETE
uses `FOR UPDATE SKIP LOCKED` on its rows (§3.4).

**The removal of old challenges runs at most one time in 5 minutes.** It
removes rows older than 24 hours. In 10 minutes, the box limit of route 5 lets
12,000 rows come, and one pass deletes 10,000. In 5 minutes, 6,000 come.

One pass deletes at most 10,000 rows of each table. The bound must hold in
each plan of Postgres.

**The bad plan.** A DELETE of this form can delete more than the bound:

```sql
DELETE FROM t WHERE id IN (SELECT id FROM t LIMIT 10000 FOR UPDATE SKIP LOCKED)
```

It does so when the planner runs the subquery again. So the statement puts the SELECT in a
`MATERIALIZED` CTE. The test is CODE
`test_the_bound_of_the_removal_holds_in_a_bad_plan`. It forces the bad plan.

| Table | A row leaves after |
|---|---|
| `operator_signin_code` | 7 days. The total limit reads 72 hours back |
| `operator_setup_ticket` | 24 hours |
| `operator_webauthn_challenge` | 24 hours |

The test is CODE `test_a_request_removes_old_rows`, and PK has the same case.

### 6.2 Migration B, in OPC-PK-2a-i

| Table or column | Columns | Notes |
|---|---|---|
| `operator_passkey` (new) | `id`, `operator_id`, `credential_id` (unique), `public_key`, `sign_count`, `transports`, `aaguid`, `backup_eligible`, `backup_state`, `label`, `created_at`, `last_used_at`, `removed_at`, `removed_by` | Public data only. A removed row stays for the record |
| `operator_webauthn_challenge` (new) | `id`, `purpose` (`register` or `signin`), `flow_hash`, `challenge`, `operator_id` (can be empty), `expires_at`, `consumed_at`, `created_at` | One use. Life: 5 minutes. For `register`, `flow_hash` is the hash of the ticket or of the session that called route 3, and route 4 compares it. For `signin`, it is the hash of the flow id |
| `operator.passkey_user_handle` (new column) | 32 random bytes, can be empty | The user id of WebAuthn. It is not the address |
| `operator_session.auth_method` (new column) | `passkey` or `setup`, can be empty | An old session has no value |
| `operator_session.passkey_id` (new column) | Can be empty | Route 8 ends the sessions that this passkey made |

**Old code and the new schema.** Each new column can be empty, and no old
query names one. So the code of the release before runs on the new schema.

**No change to `allowed_methods` or `directory_subject`.** They stay. A later
release can drop them, after OPC-PK-3b, as its own slice.

---

## 7. The records, by name

Each record goes through `_audit` in `CC/main.py`, in the shape of OPC-ID-3.
The target kind is `operator`, and the target is the address.

| Event | Action | Actor kind | Detail |
|---|---|---|---|
| A code went to a staff address | `operator.code_sent` | `system` | Nothing more |
| A send to a staff address failed | `operator.code_send_failed` | `system` | The transport, and no text of the mail |
| A send or a try met a limit, for a staff address | `operator.code_limited` | `system` | `which`: `send`, `try` or `total`. At most one record for one address in one minute, as `CC/operator_breakglass.py` does |
| The first admin's row was made | `operator.bootstrap` (it exists) | `staff` | The role |
| A sign-in | `operator.signin` (it exists) | `staff` | `method`: `passkey` or `setup` |
| A refused sign-in of a known person | `operator.signin_refused` | `system` | `why`: one word of a fixed list |
| A person added a passkey | `operator.passkey_added` | `staff` | The id and the label of the passkey |
| A person removed a passkey | `operator.passkey_removed` | `staff` | The id, the label, the sessions ended |
| An admin reset the passkeys | `operator.passkey_reset` | `staff`, or `breakglass` | The reason, the count removed, the sessions ended |

**The fixed list of `why`:** `code`, `window`, `state`, `inactive`, `passkey`,
`counter`, `challenge`, `handle`.

**Which act is a stamp of the staff row (task 6973).** Staff shows "Changed
by" from the newest stamped act of a row. A person adds and removes their own
passkey, so `operator.passkey_added` and `operator.passkey_removed` are not
stamped. A stamp there would hide the admin who last changed the role.
`operator.passkey_reset` is the act of an admin on another person, so it is
stamped.

Activity shows all three acts. Fence:
`tests/unit/test_operator_record_source.py`.

**The staff-only records come after the answer (M3 of the audit).**
`operator.code_sent`, `operator.code_send_failed`, `operator.code_limited`
and a refused try of routes 1 and 2 exist only for a staff address. A write
in the request would change the statements and the time for staff. So the
background task writes each one, after the answer, on its own connection.

**`SECRET_FIELDS` in `CC/audit.py` gets 3 names.** OPC-PK-1b adds `code` and
`ticket`. OPC-PK-2a-i adds `challenge`. `_audit` then refuses a detail with
one of them.

**Routes 3 and 4 write one refusal record in one minute.** They have no limit
of calls. So the holder of a dead ticket, or of a session older than 10
minutes, could fill the record. The mark counts for each person and each word
of `why`. Each call still writes its log line. The test is PK
`test_a_dead_ticket_and_an_old_session_write_one_record_a_minute`.

**The 409 at 5 passkeys writes its log line, and no record.** It is a limit and
no refused sign-in.

**A stranger writes no record.** A request for an address that is not staff
writes one log line, `operator.signin_refused`, with no address in it. So the
record table does not fill with the addresses of strangers.

**A record or a log line never holds one of these 6 things:**

- a code
- a challenge
- a ticket
- a session token
- a key
- the public key of a passkey

The id of a passkey is not a secret, and a record can hold it.

**The Activity words.** `OC/lib/activityWords.ts` gets one line of text for
each new action, so Team, Activity shows a sentence and not a code word.

---

## 8. The limits, the numbers and the seams

### 8.1 The code rules: one seam, two stores

`packages/acb_auth/acb_auth/email_otp.py` holds the owner's numbers of
2026-08-23 and the rules of the customer's code. The Console cannot call it
(§2.2). The plan extracts the rules, and copies none.

**The seam.** A new module, `packages/acb_common/acb_common/otp_rules.py`,
holds what both planes share. It has no database code.

| In the seam | Today in `email_otp.py` |
|---|---|
| `VERIFY_MAX_ATTEMPTS = 5` | The same name |
| `VERIFY_WINDOW_S = 600` | The same name |
| `SEND_MAX_PER_WINDOW = 3` | The same name |
| `SEND_WINDOW_S = 3600` | The same name |
| `canonical_identifier` | The same name |
| `send_allowed(count)` and `try_allowed(count)` | The comparisons inside `_gate_send` and `consume_token` |

`email_otp.py` then imports these names from the seam, and its behaviour does
not change. `CC/operator_code.py` imports the same names.

**What stays in each plane.** The SQL stays in its plane, because each plane
has its own database and its own engine. The customer store has two halves for
each send, because Auth.js calls it two times. The Console makes, stores and
sends a code in one step, so it has one half.

| Number or rule | Value | Source |
|---|---|---|
| Digits | 6, from `secrets.randbelow` | The customer code has 6 |
| Life of a code | 10 minutes | `DEFAULT_OTP_MAX_AGE_S` of the customer app |
| Sends | 3 for one address in one hour | The seam |
| Tries | 5 for one address in 10 minutes. The Console refuses the sixth, also with the correct code | The seam |
| After the limit of tries | The open code is useless | `email_otp.py` does the same |
| One live code | A new send makes the older code useless | Choice C-5 |
| One use | One `UPDATE ... RETURNING` sets `consumed_at` | `email_otp.py` does the same |
| The lock | `pg_advisory_xact_lock` on the address, in the transaction that counts and writes | `email_otp.py` does the same |
| The stored value | HMAC-SHA-256 of salt, address and code, with `OPERATOR_CODE_SECRET`. The salt is 16 random bytes for each row | The customer store salts with `AUTH_SECRET` |
| The compare | `hmac.compare_digest` | The standard library |

### 8.2 The mail sender of the Console

**The Console sends the code itself.** It makes the code, so no other program
sees it. A new module, `CC/operator_mail.py`, has one function: send one text
mail to one address.

| Rule | Value |
|---|---|
| Transports | `resend`, through `httpx` and the HTTP API. `smtp`, through `smtplib` of the standard library |
| TLS | Necessary for each host but `localhost`, `127.0.0.1` and `::1`. The customer seam has the same rule |
| The certificate | `smtp` checks it with `ssl.create_default_context()`. A certificate that is not valid stops the send |
| The SMTP port | Port 465 uses TLS from the start. Each other port needs STARTTLS before the first command with data |
| The greeting name | The domain of the sender address, and never the name of the box |
| The config | The function takes a config object. It reads no env. `CC/operator_passkey_config.py` builds the object in OPC-PK-1b |
| The database | The task holds no database connection while it sends (S1 of the second audit) |
| The recipient | One address. No list, no display name, no line break |
| Time limits | 10 seconds to connect. 30 seconds for the whole send, for both transports. A server that sends one byte at a time does not extend it |
| When it runs | After the HTTP answer, in a background task (§10) |
| A failed send | One log line and one record, `operator.code_send_failed`, with no code in them. The person asks for a new code |
| The failure log line | Its message text holds the transport and a safe reason. It holds no key, no address and no text of the mail |
| The errors | `send_text_mail` raises only `MailRefused`, `MailSendFailed` or `MailNotConfigured` |
| New packages | None. `httpx` is in the Console's `pyproject.toml` |

**This is the first mail seam of the Console plane, and the only one.** A
later mail of the Console uses this module. Today it sends the sign-in code
only. The alert of DEF-7 stays a log line (§17).

**The limit of 30 seconds has 2 tests.** MAIL
`test_a_slow_relay_does_not_hold_the_send_past_the_limit` covers `smtp`. MAIL
`test_a_slow_resend_answer_does_not_hold_the_send_past_the_limit` covers
`resend`. Each one uses a server that sends one byte at a time.

**What `MailConfig` refuses.**

- A key, a user or a password with white space at an end.
- An encoded word (`=?`) in an address, in the subject or in the brand name.
- A field of a wrong type. The port is a number, and not text.

**OPC-PK-1b converts each env value before it builds the config.** The port
becomes a number there. So `MailConfig` gets typed values, and it converts
nothing.

**The sends run in a pool of 4 threads (built in OPC-PK-1b).** The Console
drops a mail that waits over 5 seconds for a thread. It then writes
`operator.code_send_failed` with the reason `busy`. So 40 slow mails cannot
stop the other routes. The reason `timeout` means "perhaps sent": the
server did not answer in time, and the mail can still arrive.

**A mail dropped as `busy` writes one log line and one record.** The log
line holds the reason `busy`, and no address.

**An accepted risk, measured by the verifier of OPC-PK-1b.** A stranger
knows 5 or more staff addresses with open windows. While the mail relay is
slow, the stranger fills the pool of 4.

- The Console then drops the mail of a real person.
- That ask still uses 1 of the 3 sends of the hour.
- The person asks again.
- The way out is the passphrase, a passkey, or an admin.

**Two notes for OPC-PK-1b.**

1. The first test send must prove that Resend accepts a quoted display name in `from`.
2. OPC-PK-1b adds its file to the permitted importers of `operator_mail`. The fence is MAIL `test_only_permitted_files_import_the_sender`.

**The background task and the pool.** The task first sends the mail, with no
connection. Then it takes a connection, writes the record, and gives the
connection back. So a slow mail server cannot empty the pool. The test is
CODE `test_the_mail_send_holds_no_database_connection`. It uses a pool of 1
and a sender that waits: a second call of route 1 answers before the mail ends.

**The text of the mail** has the code, its life and the brand name. It has
one more line: "If you did not ask for this, tell an admin." It has no link.

### 8.3 The other numbers

| Number | Value | Why |
|---|---|---|
| Life of a set-up ticket | 10 minutes, one use | A person sets up a passkey in one sitting |
| Life of a challenge | 5 minutes, one use | The prompt of the browser can wait for a person |
| The set-up window | 72 hours. A constant, `SETUP_WINDOW_HOURS`, and no setting | Choices C-4 and C-25 |
| Passkeys for one person | 5 | A phone, a laptop, a key, and 2 spare. Choice C-7 |
| A fresh session | 10 minutes from `issued_at`, for routes 3, 4 and 8 with a session | Choice C-8 |
| The limit of one client address | In one minute: 10 calls of route 1, 20 of route 2, 20 of route 5 and 20 of route 6 | A stranger then spends only the own limit |
| The box limit | In one minute: 300 calls of route 1, 600 of route 2, 1,200 of route 5 and 1,200 of route 6 | A backstop only, against many addresses at one time |
| The total limit of wrong tries | 20 for one address. The table below gives the start of the count | See the arithmetic below |

**The client address (M9 of the audit).** The Console listens on a local
address, so each call has the address of the console app. The limit needs the
address of the browser.

1. Caddy sets `X-Real-IP` to the address of the connection. OPC-PK-2d adds the line to the operator site of each box. The Aroh half is `deploy/gcp/caddy/Caddyfile.template` (task 7042). The Metorite half is `deploy/hostinger/caddy/Caddyfile`, and it is open. A merge is not a release: §13.2 step 6 checks the box.
2. The console app reads only `X-Real-IP`. It sends the value to the Console as `X-Operator-Client-IP`. OPC-PK-2b builds it.
3. The Console reads that header only from a loopback peer, as `_trusted_peer` does in `apps/services/gateway/gateway/public_door.py`. From each other peer, the call counts in the shared group.
4. OPC-PK-1b builds the limits of routes 1 and 2, and OPC-PK-2a-i the limits of routes 5 and 6. Routes 3 and 4 have no limit: they need a ticket or a session.
5. A call with no header counts in one shared group. So a deploy with no header keeps a limit, and it is a strict one.

**A client can set `X-Real-IP`, until Caddy replaces it (F4 of the second
audit).** The `header_up` line of OPC-PK-2d replaces the value of the client.
On a box with no such line, a client sends each value that it wants. The
limit of the client address is then no control, and only the box limit
holds. So a flip needs OPC-PK-2d live on that box (§13.2, step 6).

**The gap, from the merge of OPC-PK-2b until OPC-PK-2d is live on a box.**
Each call reaches the Console from loopback, so the Console reads the
header. A stranger who sends any `X-Real-IP` can then do 3 things:

1. Go round the limit of the client address.
2. Fill the box limit.
3. Use the 10 calls of the client address of a known person.

The limits of one mail address still hold, because they are rows: 3 sends, 5
tries and 20 in total. So "merged" is not enough for a flip. OPC-PK-2d must
be live on that box.

**An accepted risk: IPv6.** One client is one /64. A person with one /48
has 65,536 of them, and 30 of them fill the box limit of the code step.
Passkeys and the passphrase still work then. The way out is a block of that
/48 at the firewall or at Caddy, which is an owner act on the box. The task
of the flip names this risk.

**A Cloudflare proxy changes the address.** With a proxied DNS record,
`{remote_host}` is an address of Cloudflare, and not of the person. Then
many people share one limit. The repo cannot say which DNS mode
`operator.aroh.si` or `operator.metorite.com` uses. Questions P-15 and P-16
ask. For a proxied host, the owner gives the Caddy line that the box needs.

**Who can reach the 2 programs (S3 of the second audit).**

- The Console binds `127.0.0.1`: port 8090 in `deploy/hostinger/acb-customer-console.service`, and port 18090 in `deploy/gcp/release.sh`.
- Each program of the same box can reach it. The gateway and the workbench run there too. So the loopback peer is a low wall, and not a proof of the console app.
- The console app runs `next start -p 3002` with no host. So it binds each address of the box, and only the firewall keeps a stranger from port 3002.
- A caller who reaches port 3002 directly sets `X-Real-IP` freely. That caller still meets the box limit.

The test is SET `test_the_console_unit_binds_the_loopback_address`. It reads
the unit file and the release script for `--host 127.0.0.1`. The case CODE
`test_the_client_header_counts_only_from_a_loopback_peer` covers point 3.

**How the Console counts an address (S4 of the second audit).** It passes
each address through `normalize_address` of
`packages/acb_common/acb_common/door_limiter.py`. So an IPv6 address counts
by its /64. The case is CODE `test_an_ipv6_client_counts_by_its_64`.

**The counts of the client address and of the box live in the process.**
`CC/operator_breakglass.py` counts the same way. Each Console of today
starts one worker. With more workers, each worker has its own count, so the
true limit is the number times the count of workers. A restart clears each
count. The limits of the address are not in the process: they are rows
(§8.1), so a restart and a second worker do not change them.

**What a limit can stop.** A stranger who meets the limit stops only the own
address. The box limit can stop the code step and the passkey step for each
person, for as long as the flood lasts. It needs many addresses at one time.
No limit stops a person who has a session, and none stops the emergency way.

**The total limit, and its arithmetic.** With 5 tries in 10 minutes, a window
of 72 hours gives 432 groups of tries, or 2,160 guesses. That is 1 chance in
463. The total limit is 20 wrong tries. That is 20 in 1,000,000, or 1 chance
in 50,000 for one window. After the limit, the window closes, and an admin
resets the person.

**The count, for each kind of address (F1 of the second audit).** Each
address has a count, so the rule is the same for each one.

| The address | The count starts at | After 20 wrong tries |
|---|---|---|
| A staff row with an open window | `setup_opened_at` of that row | The window closes. Each try answers 401 |
| A staff row with a closed window, such as each person with a passkey | 72 hours back | Nothing changes. Each try answered 401 before, and answers 401 after |
| A stranger, and the bootstrap address on an empty list | 72 hours back | Each try answers 401 |

**The total limit always answers 401 `not accepted`, and never 429.** So the
answer after the limit is the answer of a wrong code. Only the rule of 5
tries in 10 minutes answers 429, and it does so for each address. The test
is CODE
`test_the_total_limit_answers_the_same_for_a_stranger_a_staff_row_and_a_passkey_person`.

**A new row starts a new count.** A new staff row counts from its own
`setup_opened_at`. So the wrong tries that a stranger made on that address
before do not count against the new row. A reset starts a new count too.

**The bootstrap address.** It has no row and no window before the first
sign-in. Its limit is 20 wrong tries in 72 hours, from the same table. So
the guess on an empty list has an end too. A stranger can hold that limit
full: §13.3 has the ways out.

---

## 9. The threats, and the test of each one

Each row names its fence (R7). Each test file is new, and its slice makes it.
A rule is advisory until its slice merges.

| File | Short name | Slice |
|---|---|---|
| `tests/unit/test_otp_rules_seam.py` | SEAM | OPC-PK-1a. OPC-PK-1b owes the 2 cases of T25 |
| `tests/unit/test_operator_mail.py` | MAIL | OPC-PK-1a |
| `tests/unit/test_operator_code_signin_r8.py` | CODE | OPC-PK-1b |
| `tests/unit/test_operator_passkey_settings.py` | SET | OPC-PK-1b |
| `tests/unit/test_operator_passkey_r8.py` | PK | OPC-PK-2a-i, and OPC-PK-2a-ii for routes 7 to 9 |
| `tests/unit/test_operator_signin_paths.py` | PATHS | OPC-PK-1b. OPC-PK-3a and OPC-PK-3b extend it |
| `OC/lib/passkeySignin.test.ts` | APP | OPC-PK-2b |
| `workbench/operator_console/e2e/passkey/walk.mjs` | E2E | OPC-PK-2b |

CODE and PK run on a real Postgres (R8). Show each test red first.

| # | The threat | What stops it | The test case |
|---|---|---|---|
| T1 | A stranger learns who is staff from the answer | One status and one body for each address | CODE `test_a_stranger_and_a_staff_address_get_the_same_answer` |
| T2 | A stranger learns it from the time | The same statements on each path. The mail and the staff-only records come after the answer (§10) | CODE `test_the_two_paths_run_the_same_statements`, `test_the_two_check_paths_run_the_same_statements`, `test_a_slow_mail_server_does_not_slow_the_answer`, `test_a_staff_record_is_written_after_the_answer` |
| T3 | A stranger learns it from the limit | The limit counts each address | CODE `test_the_fourth_send_answers_429_for_a_stranger_too` |
| T4 | A person guesses the code | 5 tries, under the lock | CODE `test_the_sixth_try_is_refused_with_the_correct_code`, `test_two_tries_at_the_same_time_count_as_two` |
| T5 | A person uses a code two times | One use | CODE `test_a_code_works_one_time` |
| T6 | A reader of the database signs in | The table holds only the HMAC | CODE `test_the_table_holds_no_code` |
| T7 | A flood of mail to one person | 3 sends in one hour | CODE `test_the_fourth_send_sends_no_mail` |
| T8 | A code admits a person who has a passkey | No mail, and the check refuses. Both tests need the table of migration B | PK `test_a_person_with_a_passkey_gets_no_mail`, `test_a_code_does_not_admit_a_person_with_a_passkey` |
| T9 | A code admits a person after the window | The window | CODE `test_a_code_after_the_window_is_refused` |
| T10 | A ticket opens a page of the console | A ticket is not a session | CODE `test_a_setup_ticket_opens_no_operator_route`. It calls each row of `MATRIX` |
| T11 | A person gets a session with no passkey | The session is made only in routes 4 and 6 | PK `test_no_session_exists_before_the_first_passkey` |
| T12 | The old route is a side door | 403 with the setting on | CODE `test_the_token_route_admits_nobody_with_the_setting_on` |
| T13 | A challenge is used again, or in another flow | One use, and the flow hash | PK `test_a_challenge_works_one_time`, `test_a_challenge_of_another_flow_is_refused`, `test_a_challenge_of_another_ticket_is_refused`, `test_a_challenge_of_another_session_is_refused` |
| T14 | An answer made for another site | The exact origin from the setting, and the RP ID from its host | PK `test_an_answer_for_another_origin_is_refused`, `test_an_answer_for_another_rp_id_is_refused`. SET `test_the_rp_id_is_the_host_of_the_origin` |
| T15 | A passkey with no check of the user | User verification is necessary | PK `test_an_answer_with_no_user_verification_is_refused` |
| T16 | A copy of an authenticator | The counter rule of the library | PK `test_a_lower_counter_is_refused_and_recorded`, `test_a_counter_of_zero_passes` |
| T17 | A stranger takes the first admin | Only the bootstrap address, on an empty list, under a lock. `POST /operators` and the rescue `add` answer 409 on an empty list | CODE `test_only_the_bootstrap_address_starts_an_empty_list`, `test_the_bootstrap_does_nothing_on_a_list_with_a_row`, `test_two_bootstraps_at_the_same_time_make_one_row`, `test_the_shared_key_adds_nobody_to_an_empty_list`, `test_the_bootstrap_address_has_a_total_limit_of_tries` |
| T18 | An admin resets the own passkeys | `guard_not_self` | PK `test_nobody_resets_the_own_passkeys` |
| T19 | An old session stays after a reset, or a sign-in races it | The lock on the staff row. The reset ends each session and consumes each code, ticket and challenge | PK `test_a_reset_ends_each_session_of_the_person`, `test_a_sign_in_that_races_a_reset_gets_no_session`. The second uses 2 connections |
| T20 | A person removes the last passkey | A count under a lock | PK `test_the_last_passkey_stays`. It uses 2 connections |
| T21 | A person comes back after a deactivation | One transaction stops all | PK `test_a_deactivated_person_has_no_code_no_ticket_and_no_passkey` |
| T22 | A stolen session adds a passkey | The fresh session rule | PK `test_an_old_session_adds_no_passkey`, `test_an_old_session_removes_no_passkey` |
| T23 | A secret in a log or a record | The rule of §7 | PK `test_no_record_and_no_log_line_holds_a_code_a_challenge_or_a_token` |
| T24 | A wrong setting opens the door, or closes it with no message | 503, and the name of the setting | SET `test_an_unknown_value_answers_503`, `test_each_missing_part_answers_503_and_names_it`, `test_no_503_body_holds_a_value` |
| T25 | The numbers of the two planes differ | One seam | SEAM `test_both_planes_read_one_set_of_numbers`, `test_the_console_defines_no_number_of_its_own`. OPC-PK-1b owes both, because `CC/operator_code.py` does not exist before it |
| T26 | The Console reads the tenant database | No import of `acb_auth` | SEAM `test_the_console_does_not_import_acb_auth`. It reads the syntax tree |
| T27 | Hand-written cryptography | The library does each check | PK `test_the_passkey_module_calls_the_library`. It reads the imports of `CC/operator_passkey.py` |
| T28 | A private key or a secret in the passkey table | A fixed column list | PK `test_the_passkey_table_holds_public_data_only` |
| T29 | A code leaves in clear text | TLS, and one recipient | MAIL `test_a_host_that_is_not_local_needs_tls`, `test_a_recipient_with_a_line_break_is_refused` |
| T30 | A brand fork of the sign-in | The parity list | `OC/lib/parity.test.ts`, and `test_no_signin_code_reads_the_brand` in `tests/unit/test_aroh_operator_signin_settings.py` |
| T31 | A ticket or a flow id in the page script | `httpOnly` cookies | APP `test_the_ticket_and_the_flow_live_in_httponly_cookies` |
| T32 | One more open ticket enrols one more passkey | Routes 3 and 4 read the person again. The first passkey consumes each ticket | PK `test_a_second_ticket_enrols_nothing_after_the_first_passkey` |
| T33 | A session of before the flip stays open | `_staff_session` refuses an empty `auth_method` with the setting on | PK `test_a_session_of_before_the_flip_is_refused` |
| T34 | A stranger stops each sign-in with a flood | The limit of the client address, before the box limit | CODE `test_one_client_address_meets_its_own_limit`, `test_the_box_limit_is_a_backstop`, `test_a_call_with_no_client_header_shares_one_group`, `test_route_2_has_a_client_limit`, `test_the_client_header_counts_only_from_a_loopback_peer` |
| T35 | A passkey of one person signs in another | Route 6 compares the user handle | PK `test_an_answer_with_another_user_handle_is_refused` |
| T36 | A repeat add, or a PATCH with no change, opens a window | Only the 3 events of §3.1 | CODE `test_a_repeat_add_opens_no_window`, `test_a_patch_with_no_status_change_opens_no_window`, `test_a_suspended_person_loses_each_way_in`, `test_a_reactivation_opens_the_window`. OPC-PK-1b builds the PATCH rules for the codes and the tickets. OPC-PK-2a-ii adds the passkeys and the challenges to the same statements, with PK `test_a_deactivated_person_has_no_code_no_ticket_and_no_passkey` |
| T37 | Endless guesses over a window | The total limit of 20 | CODE `test_the_total_limit_closes_the_window`, `test_the_total_limit_answers_the_same_for_a_stranger_a_staff_row_and_a_passkey_person` |
| T38 | A guess from another browser spends the person's code | The flow id of the send | CODE `test_a_try_with_another_flow_does_not_spend_the_code`, `test_tries_with_another_flow_do_not_use_the_limit_of_the_address` |
| T39 | A box with the setting off loses its only way in | §13.4 | PATHS `test_a_box_with_the_setting_off_keeps_a_way_in` |
| T40 | A secret word in a record detail | `SECRET_FIELDS` | CODE `test_audit_refuses_a_code_and_a_ticket`, PK `test_audit_refuses_a_challenge` |
| T41 | A stranger keeps the first admin out for good | The 2 ways of §13.3. A new row starts a new count | CODE `test_an_empty_list_recovers_by_off_add_on`, `test_a_new_row_starts_a_new_count` |
| T42 | A client sends a false `X-Real-IP` | Caddy replaces it (OPC-PK-2d). The Console reads the header only from a loopback peer | `tests/unit/test_aroh_operator_site.py` for Aroh, `tests/unit/test_caddy_auth_gate.py` for Metorite, the request of §13.2 step 6, CODE `test_the_client_header_counts_only_from_a_loopback_peer` |
| T43 | A slow mail server empties the pool | The task holds no connection while it sends | CODE `test_the_mail_send_holds_no_database_connection` |
| T44 | Two routes lock in 2 orders and stop each other | One lock order (§3.4) | PK `test_each_route_takes_its_locks_in_one_order` |
| T45 | A code goes to a false mail server | `smtp` checks the certificate | MAIL `test_a_certificate_that_is_not_valid_is_refused`, `test_port_465_uses_tls_from_the_start`, `test_each_other_port_needs_starttls` |

**More cases that the slices owe.**

| Case | Test |
|---|---|
| An address of any mail domain gets in | CODE `test_an_address_of_any_domain_gets_a_code` |
| The Console refuses the sixth passkey | PK `test_the_sixth_passkey_answers_409` |
| The passphrase still opens the console with the setting on | APP `test_the_passphrase_works_with_passkey_signin_on` |
| A reset with the shared key writes a `breakglass` record | PK `test_a_reset_with_the_shared_key_is_a_breakglass_record` |
| A failed send writes a record | CODE `test_a_failed_send_writes_a_record` |
| Old rows leave | CODE `test_a_request_removes_old_rows` |
| A passkey person shows as signed in on the Staff row | PK `test_a_person_with_a_passkey_shows_as_signed_in` |

**Two risks have no full fence.**

**Risk 1: the mailbox.** In the set-up window, a person who reads the mailbox
can set up a passkey first. Three things limit it: an admin opens the window,
the window ends, and the record names each added passkey. Team, Staff shows
the count of passkeys on each row.

**Risk 2: a stranger locks out one new or reset person (M10 of the audit).**
The stranger knows the address. Three sends in one hour use the limit of the
person. Each send makes the older code useless. Five wrong tries with the
flow id of a send make the live code useless, and 20 close the window. A
person with a passkey is not touched.

- **The reduction.** Each code row holds the hash of the flow id of its send. The Console refuses a try with another flow id, or with none. That try does not spend the code, and it counts in neither the 5 nor the 20 (§4.1). It counts only in the limit of the client address, which is 20 calls of route 2 a minute.
- **What stays.** A stranger who sends first owns the live code, and has its flow id. So the stranger can still make the person's code useless, and can use the 3 sends.
- **The way out.** An admin resets the person, and both do the set-up in one sitting. Activity shows the cause: `operator.code_limited`.
- **The wait (S8 of the second audit).** A reset does not clear the 3 sends of the hour. So after a flood of sends, the person can wait up to one hour for a new code.
- **Measured by the verifier of OPC-PK-1b.** One stranger with one own send and 20 tries closes the window of a known person in about 30 minutes.
- **The old flow id of the stranger stays valid for 72 hours.** So the stranger needs no new send for more tries.
- **This is an accepted risk.** The way out is the reset by an admin.
- **If the flood does not stop,** the admin tells Ishaan.

**A passkey is bound to the origin by the browser.** So a false page cannot
use a passkey. It can ask for a code, and that is why a code admits nobody
who has a passkey.

**The Console does not check `crossOrigin` and `topOrigin`.** They say that the
page ran inside a frame of another site. The library refuses nothing for
them. The check of the origin holds, because the frame still has our origin. So
the fence is a header: OPC-PK-2b forbids each frame of the sign-in pages (line
114).

---

## 10. The same answer, in the same time

**The rule (R-2).** Route 1 gives one status and one body for each address
with a correct form. The time of the answer does not depend on who the
address is.

**How the route keeps it.**

1. It computes the hash of the address and takes the lock on it.
2. It counts the sends of that address in the last hour. Each address has a count.
3. It reads the staff row and the live passkeys of the address. A stranger has none.
4. It makes a code and its hash, for each address.
5. It writes one row, for each address. A stranger's row has no `operator_id`, and a random hash.
6. It answers 202.
7. After the answer, a background task sends the mail, or sends nothing. The same task writes each staff-only record, on its own connection (§7).

**The log of a failed record.** When the task cannot write a record, the
log line holds the act and the class of the fault. When the fault has them,
it also holds the `sqlstate`, the table name and the constraint name. It
never holds the statement, its parameters or the message text.

**Who gets the mail.** An active person with no passkey and an open window
gets it. The bootstrap address gets it while the staff list is empty. Each
other address gets nothing.

So each path runs the same statements, and the mail server is not in the
path of the answer.

**How a test proves it.** A test of a wall clock alone fails by chance. So 3
cases prove the rule from 3 sides.

| Case | What it proves |
|---|---|
| `test_a_stranger_and_a_staff_address_get_the_same_answer` | The status, the body and the headers are equal, byte for byte |
| `test_the_two_paths_run_the_same_statements` | A recorder on the connection gives the same list of SQL statements for both paths |
| `test_a_slow_mail_server_does_not_slow_the_answer` | With a mail sender that waits 2 seconds, each path answers in less than 500 ms |

**Route 2 keeps the same rule.** It takes the lock, counts the tries, charges
one try and compares one hash, for each address. Then it answers. A refused
try writes its record after the answer. The case
`test_the_two_check_paths_run_the_same_statements` proves it with the recorder.

**Route 5 takes no address.** It gives each caller a challenge and an empty
list of passkeys. So it shows nothing about a person.

---

## 11. The libraries

**No slice writes cryptography by hand.** A library checks each WebAuthn
answer. Test T27 reads the imports.

| Side | Library | Why |
|---|---|---|
| Python, the Console | `webauthn` on PyPI (the project `py_webauthn` of Duo Labs) | It makes the options and checks both answers. Its 5 needs are small, and the Console has `cryptography` |
| Browser, the console app | None. `OC/lib/webauthn.ts` | It turns the JSON options into the browser call and back: base64url and nothing more. It does no cryptography, and the Console checks each answer |

**What a search found on 2026-12-28.**

- The PyPI record of `webauthn` gives version 3.1.0, of 2026-12-18. It needs Python 3.10 or newer. Its home is `github.com/duo-labs/py_webauthn`.
- Three releases came in 2026: 3.0.0 in June, 3.0.1 in September, 3.1.0 in December.
- OPC-PK-2b-i took no npm package (Ishaan's limit for the lane: no new dependency). The next line stays as a record.
- The npm record of `@simplewebauthn/browser` gives version 14.2.0, with the MIT licence and no needs. Its home is `github.com/MasterKale/SimpleWebAuthn`.

**What the search did not confirm.**

- The date of version 14.2.0 on npm. One page said "a week ago", and no record gave the date.
- The open security reports of each project.
- The exact counter rule of version 3.1.0. The builder reads it in the library at build time.
- That version 14 of the browser library reads the JSON of version 3.1.0 with no change. Case E2E proves it.

**The builder checks each of the 4 again**, and pins the versions in the
lock files. A new package in the Console is a supply choice, so the review of
OPC-PK-2a-i reads the 5 needs.

### 11.1 The WebAuthn choices

| Choice | Value | Why |
|---|---|---|
| The challenge | 64 random bytes, the default of the library, kept in the table, one use, 5 minutes | The server makes it, and binds it to the flow |
| The origin and the RP ID | The origin setting, and its host as the RP ID. The library compares both exactly | Nothing comes from a request header |
| User verification | Necessary, at set-up and at sign-in | A passkey alone is then 2 factors |
| The key on the device | A discoverable passkey is necessary | Route 5 then needs no address |
| Attestation | `none` | Choice C-6 |
| The user id | `operator.passkey_user_handle`, random | The address is not a good id, by the WebAuthn standard |
| The algorithms | ES256 (-7) and RS256 (-257). The options offer both, and the check takes no other one | Each platform has ES256, and Windows Hello uses RS256. No EdDSA: the loader of the library does not check that the key is a point, and a false point has a signature that anybody can make |
| The new public key | The Console loads it one time at set-up, with the decoder of the library. ES256 takes P-256 only. RS256 takes 2048 to 8192 bits. The algorithm must fit the kind of key | The library has no smallest size, and it loads the key only at a sign-in. A stranger can forge a short RSA key |
| A stored key at a sign-in | The same rule again | It guards a later change of the list |
| The exclude list at set-up | The live passkeys of the person | One device does not get 2 passkeys |
| The counter | The Console stores it and gives it to the library at each check | A counter of 0 passes. Many synced passkeys report 0 |
| A lower counter | The library refuses. The Console answers 401 and writes `operator.signin_refused` with `counter` | An admin decides on a reset. The Console removes nothing by itself |
| What the table holds | The id, the public key, the counter, the transports and the 2 backup flags | Public data only |

---

## 12. Both brands, and the look

**One code path.** The values of a brand come from settings: the origin, the
sender, the brand name and the first admin. The RP ID is the host of the
origin. No file under
`CC/` reads the brand.

**The parity test covers the sign-in pages.** OPC-PK-2b adds each new page
file to `OC/lib/parity.test.ts`. A page that takes the product name gets a
row with its reason. A file that decides a sign-in reads no brand.

**The look.** `workbench/operator_console/DESIGN.md` and `AGENTS.md` bind
each page. OPC-PK-2b uses the shared parts of `OC/app/ui` and adds no colour.

| Page | What it has |
|---|---|
| Sign in | One main button with a key icon: **Sign in with a passkey**. Below it: **First time here? Use a code**. The small text: "On a new device, use the passkey of your phone, or ask an admin to reset it." A person who has a passkey gets no code (T8) |
| The code step | One field for the address. Then one field for 6 digits. One line: "If this address is on the staff list, a code is on its way." **I have a code** opens the second field with no new send, because a phone can reload the page |
| The passkey step | One main button: **Set up a passkey**. One line that says why, with the address of the account |
| Account | The list of the person's passkeys: label, made, last used. Add, and Remove |
| Team, Staff | On each row: the count of passkeys, or "Set-up open until ...". One act: Reset, with a reason. The words come from `passkeys` and `setup_open_until` of `GET /operators` (line 117). `has_signed_in` is also true for a person with a live passkey |

**Check each page** in light and dark, in both brands, and at a phone width
of 390. The skill `visual-review` holds the steps. Post the captures on the
task.

**A browser with no passkey support.** The page says so in one line, and it
names the emergency way to an admin. It offers no code there, because the code
step alone admits nobody.

---

## 13. The release order, and the way back

### 13.1 The order between the API and the app

1. **OPC-PK-1a and OPC-PK-1b merge first.** With the setting off, each new route answers 404, and nothing changes for a person.
2. **OPC-PK-2a-i merges next.** It needs the tables of OPC-PK-1b.
3. **OPC-PK-2a-ii merges after it, and before any flip.** With no reset and no deactivation rule, a box must not turn the setting on.
4. **OPC-PK-2b-i merges after OPC-PK-2a-i, and OPC-PK-2b-ii after OPC-PK-2a-ii.** With the setting off, the page is the page of today. Rule 3 stays: no flip before OPC-PK-2a-ii.
5. **OPC-PK-2c merges after OPC-PK-2a-ii.** It needs no other slice. It gives the deploy config its names. No config sets a value.
6. **OPC-PK-2d merges when its owners said yes.** It needs no other slice, and each flip needs it. It is not dark: the next release restarts Caddy.

**Both boxes restart the Console before the app.** So for a short time an old
app meets a new Console. The new routes only add, so the old app works. A new
app never calls an old Console for long, and it reads a 404 as "not
configured".

**An open tab at a flip.** A tab of before the flip posts a token to the old
route and gets 403 `signin_moved`. The app answers the old tab with 409,
because its script writes its own words over a 403. The tab then says "Sign-in
changed. Load this page again." A session of before the flip ends (§4.2).

**The migrations run before the restart** (R6). Each one only adds, so the
old code runs on the new tables.

### 13.2 The order of a flip, on one box

0. **The first stop.** Read the live commit of the box. Six slices must be live there: OPC-PK-2a-i, 2a-ii, 2b-i (the sign-in pages), 2b-ii (Account and Team), 2c and 2d. If one is not live, do not flip.
1. Read the staff list of the box: the active admins, and the rows with no window.
2. Read `OPERATOR_PASSPHRASE_FALLBACK` on the box. If it is not `1`, stop. On Hostinger no script checks it, so a person reads the file and posts the line on the task.
3. Set each value of §5 in the deploy config. Keep `OPERATOR_PASSPHRASE_FALLBACK` on.
4. On Aroh, run `infra.sh configure <full live sha>`, and release a commit that is newer than the live one.
5. Read the setting on the box. Call route 5: it must answer 200.
6. Prove the client address: send route 1 from outside the box, with a false `X-Real-IP`. Read the log line of the Console. It must hold the real address of the sender, and not the false one.
7. On an empty list, the first admin signs in by §3.5. On a list with rows, open the window of each admin by §3.7.
8. Two admins set up passkeys, and each one signs in with the passkey.
9. Post the evidence on the task: the deployed SHA, the setting, the line of step 6, and both `operator.signin` records.

Do the walk of §15.1 on the Aroh test stack before step 0 on production.
Each session of before the flip ends at step 4, so tell the staff first.

**Why step 0 is a stop.** With the setting on and no passkey routes, nobody
gets a new session. An open session lives for at most 12 hours, and the
passphrase works. The code holds a do-not-flip line at the setting, and
`apps/AGENTS.md` holds the same line.

**The super admin flag of task 7017 comes after this flip.** That flag
needs the passphrase fallback off. Rule R-7 keeps the passphrase until 2
admins of the box have passkeys. So the order on a box is:

1. The passkey flip.
2. Two admins with passkeys.
3. The passphrase goes (OPC-ID-8, Ishaan's yes).
4. The super admin flag.

`deploy/gcp/infra.sh` asks today for the fallback on, together with the
named sign-in. OPC-ID-8 owns the change of that rule.

**If step 6 fails, set the flag to `off` and release.** The cause is one of
2 things. OPC-PK-2d is not live on the box, or a proxy stands before Caddy
(§8.3).

**Step 6 uses an address that is not staff.** So it sends no mail to a real
person. The Console logs the counted address in a form that §7 permits.

### 13.3 The way back

| Case | The way back |
|---|---|
| The new sign-in fails for each person | Set the passkey sign-in to `off`, and release. On Aroh, set 2 words (see below). The passphrase opens the console (R-7) |
| The mail does not arrive | The same. A person with a passkey is not touched: a passkey needs no mail |
| A wrong value gives 503 | Correct the value in the config, and release. The 503 body names the setting |
| One person cannot get in | Another admin resets the passkeys (§3.4) |
| No admin can get in | The passphrase, and Reset on one admin row. Or the rescue script, with the shared key (`docs/operator_break_glass.md`) |
| No first admin can start: a stranger holds the total limit of the bootstrap address full | Way 1: set `OPERATOR_BOOTSTRAP_EMAIL` to another mailbox, and release. A new address has a new count. Way 2: see the steps below |
| The host of the console changes | Each passkey is dead, because the RP ID is the host. A person with the passphrase or the shared key resets each person, and each one sets up a new passkey |
| A slice must go | Revert its pull request. The tables stay, and nothing reads them |

**On Aroh, the way back is 2 words in the deploy config.**

1. Set `AROH_OPERATOR_PASSKEY_SIGNIN=off`.
2. Set `AROH_OPERATOR_IDENTITY=off`.
3. Run `infra.sh configure <full live sha>`.
4. Release a commit that is newer than the live one. A release of the live commit changes nothing.

Each other value can stay. With the first word only, `infra.sh` refuses a
config that the Google sign-in cannot use. Its message names the second word.
With complete Google parts, it accepts the first word alone.

A person can also write only the first word by hand in the metadata. Then the
Google parts decide:

- **All of them are there.** The named sign-in stays on, with Google. The passphrase still works beside it.
- **One is missing.** The render turns the named sign-in off. The passphrase is the door.

The test is `test_the_way_back_is_two_words` in
`tests/unit/test_aroh_operator_passkey_settings.py`.

**Way 2 for a first admin who cannot start (F2 of the second audit).**

1. Set `OPERATOR_PASSKEY_SIGNIN` to `off`, and release. On Aroh, change the 2 words here and in step 3.
2. Add the person with the shared key. The INSERT opens the window (§3.1).
3. Set the setting to `on`, and release, inside 72 hours.
4. The person asks for a code. The count of the new row starts at `setup_opened_at`, so the older wrong tries do not count.

Each way is an owner act on a box: an `env-write`, a release, and in way 2 a
use of the shared key. An agent refuses each one with no yes on the task.
The test is CODE `test_an_empty_list_recovers_by_off_add_on`.

**What `off` leaves on each box (S9 of the second audit).** A flip to `off`
brings back the named sign-in of before, if the box has one.

| Box | The ways in with the setting `off` |
|---|---|
| Metorite production | The Supabase path, until OPC-PK-3b. The passphrase |
| Aroh, before and after OPC-PK-3a | The passphrase only. Aroh has no Supabase, and Google admits no `dewin.in` person (§1) |

So on Aroh, the passphrase is the full way back from the first day.

**On Aroh, a change of the config needs 3 steps**, as §5.4 of
`operator_signin_and_record.md` says. A release of the live commit renders
nothing.

**`aroh-prod-1` gives no SSH today.** So nobody can run the rescue script
there, and the passphrase is the only emergency way on Aroh production. The
gate of OPC-ID-8 gets one more point: a person ran the rescue script on that
box one time, before the passphrase goes.

**A session that a passkey made stays valid after a flip to `off`.** It is a
session of a named person, and it ends by its own time limits.

### 13.4 A box with the setting off keeps its way in

**The rule.** With `OPERATOR_PASSKEY_SIGNIN` off on a box, no merged slice
locks out the staff of that box. Production takes `main` at the next release
slot, so a merge is a change on each box.

| Slice | What it removes | What it does to the Metorite console at its next release |
|---|---|---|
| OPC-PK-1a to OPC-PK-2c | Nothing | Nothing. Each new route answers 404, and the page is the page of today |
| OPC-PK-2d | Nothing | The release installs the Caddy file and restarts Caddy. The operator site sends one more header to the console app. No sign-in changes |
| OPC-PK-3a | The direct Google token source of AROH-5 (`OPERATOR_TOKEN_SOURCE=google`) | Nothing, if its source is `supabase`. The Google button of that console goes through Supabase, and OPC-PK-3a does not touch that path. If its source is `google`, each named sign-in answers 503 at the release |
| OPC-PK-3b | The Supabase path: the provider button and the mail form | With the setting off, no named sign-in is left. Only the passphrase opens the console |

**The check before the merge of OPC-PK-3a.** Read 4 values on each box, and
post them on the task: `OPERATOR_PASSKEY_SIGNIN`, `OPERATOR_TOKEN_SOURCE`,
`OPERATOR_ADMISSION_MODE` and `OPERATOR_IDENTITY_ENABLED`.

1. Vijay confirms the 4 live values of the Metorite console. Its token source must not be `google`.
2. An agent reads the Aroh test stack and Aroh production, in a dated window.
3. No box has the setting off with the token source `google`.
4. The Aroh test stack used `google` in the walk of 2026-12-28. Set it to the passkey sign-in, or to off, first.

**The check before the merge of OPC-PK-3b.** Each box has the setting on, and
2 admins of each box signed in with a passkey in the last 7 days. Vijay
confirms it for the Metorite console. Until then, OPC-PK-3b does not merge.

**The check before the merge of OPC-PK-2d.** `tests/unit/test_caddy_auth_gate.py`
passes with Vijay's line in `.claude/OWNER_GRANTS.md`. Each owner said yes
to the restart of Caddy on the own box. A Caddy file with an error stops
each site of the box, so the builder runs `caddy validate` on both files.

**The way back after OPC-PK-3b** is the passphrase alone, on each box. So the
passphrase must not go before a box ran 30 days on passkeys.

**The test.** `tests/unit/test_operator_signin_paths.py`, case
`test_a_box_with_the_setting_off_keeps_a_way_in`. It reads the token sources
that the code knows. It fails when the setting off leaves no source for a
named sign-in. OPC-PK-3b changes the case in its own pull request, and the
reviewer of that change reads the check above. The same file has
`test_no_deploy_config_names_a_removed_token_source`: it reads each `.conf`
of `deploy/gcp` and both Hostinger examples.

**What the test cannot see.** It reads the repo, and not a box. The values of
the Metorite box are not in the repo. So the check by a person is the control,
and the test is the reminder.

---

## 14. The slices

One rung (D211): **Rung P, a person signs in with a passkey.** Its demo is a
walk on `operator.aroh.si`: Ishaan signs in with a passkey, and Activity shows
his name. The demo needs the flip, and the flip needs Ishaan's yes.

**Three slices were too big for one pull request, so this plan narrows them.**
OPC-PK-1 has 2 parts. OPC-PK-2 has 6 parts: 2a-i, 2a-ii, 2b-i, 2b-ii, 2c and 2d.
The second audit moved the Caddy line to OPC-PK-2d. OPC-PK-3 has 2 parts, and
OPC-PK-4 is one. So the plan has 11 slices.

"OPC-PK-2b" alone means 2b-i and 2b-ii.

| Slice | Task | Scope | Files | Migration | Flag | Tests | Tier | Needs |
|---|---|---|---|---|---|---|---|---|
| **OPC-PK-1a** | 7028 | The rules seam, and the mail sender. No route. **Not dark:** `email_otp.py` is live | `packages/acb_common/acb_common/otp_rules.py` (new), `packages/acb_auth/acb_auth/email_otp.py`, `CC/operator_mail.py` (new), `packages/AGENTS.md` (lines 202 and 203), `tests/fences.json` | None | None | SEAM, MAIL, and 3 live suites: `tests/unit/test_email_otp_token.py`, `tests/unit/test_auth_sql_asyncpg.py`, `tests/unit/test_signin_landing_structure.py`. And 3 fences: `tests/unit/test_db_engine_seam.py`, `tests/unit/test_console_dependency_boundary.py`, `tests/unit/test_operator_record_source.py` | HIGH (auth, live) | Nothing |
| **OPC-PK-1b** | 7028 | The setting, the code store, routes 1 and 2, the flow id, the set-up ticket, the window, the limits, the bootstrap for this mode, the 409 on an empty list, the 403 of the old route, the records, the removal of old rows. The PATCH rules for what exists in this slice: the row lock, the closed window, the used codes and tickets, the window of a reactivation | `CC/operator_code.py` (new), `CC/operator_passkey_config.py` (new), `CC/operators.py`, `CC/main.py`, `CC/store.py`, `CC/keys.py`, `CC/audit.py`, `CC/operator_rescue.py` | A (§6.1) | `OPERATOR_PASSKEY_SIGNIN`, off | CODE, SET, PATHS, and the Console half of SEAM | HIGH (identity, a migration) | OPC-PK-1a |
| **OPC-PK-2a-i** | 7029 | The passkey: routes 3 to 6, the session columns, the refusal of a session of before the flip, the fresh session rule of routes 3 and 4, the limit of 5 passkeys | `CC/operator_passkey.py` (new), `CC/main.py`, `CC/store.py`, `CC/auth.py`, `CC/audit.py`, `apps/services/customer_console/pyproject.toml`, `uv.lock` | B (§6.2) | The same | PK, for routes 3 to 6 | HIGH (identity, a migration, a new package) | OPC-PK-1b |
| **OPC-PK-2a-ii** | 7029 | Routes 7 to 9, the rescue act, and the passkeys and challenges in the PATCH statements that OPC-PK-1b built for a deactivation and a reactivation, "signed in" on the Staff list. A reactivation ends the sessions, the passkeys, the codes, the tickets and the challenges (§3.6). **It merges before any flip** | `CC/operator_passkey.py`, `CC/main.py`, `CC/store.py`, `CC/operator_roles.py`, `CC/operator_rescue.py` | None | The same | PK, for routes 7 to 9, and `tests/unit/test_operator_matrix_coverage.py` | HIGH (identity, a staff write) | OPC-PK-2a-i |
| **OPC-PK-2b-i** | 7081 | The sign-in pages of §12, the app routes for routes 1 to 6 (§4.4), the cookies, the client address header, the Activity words, and the console on the local stack with a mail sink. The app never sends `X-Forwarded-For` to the Console: uvicorn trusts loopback, and would replace the peer with that value. The sign-in pages send a header that forbids each frame | `OC/app/login/`, `OC/app/api/operator/signin/` (new), `OC/lib/passkeySignin.ts` (new), `OC/lib/webauthn.ts` (new), `OC/lib/signinPost.ts` (new), `OC/proxy.ts` (new), `OC/lib/console.ts`, `OC/lib/activityWords.ts`, `scripts/dev_up.sh`, `scripts/dev_mail_sink.py` (new), `tests/unit/test_dev_operator_stack.py` (new) | None | The same | APP, E2E, the parity test, `npm run typecheck` | HIGH (identity, a new screen) | OPC-PK-2a-i |
| **OPC-PK-2b-ii** | 7081 | The passkey list of Account, the count and Reset on Team, Staff, and the app routes for routes 7 to 9. The dialog of a reactivation (line 113) comes with task 6977 | `OC/app/api/operator/passkeys/` (new), `OC/app/team/`, `OC/app/ui/Account.tsx`, `OC/lib/staffList.ts` | None | The same | APP, E2E | HIGH (identity, a staff write) | OPC-PK-2a-ii, OPC-PK-2b-i |
| **OPC-PK-2c** | 7294 | The names of §5 in the deploy config of both boxes, the lock-out checks of both scripts, the way back in 2 words, the secret list | `deploy/gcp/render_env.sh`, `deploy/gcp/infra.sh`, `deploy/gcp/envfile.sh` (a comment), `deploy/gcp/env/customer_console.env.template`, `deploy/gcp/env/operator_console.env.local.template`, `deploy/hostinger/customer_console.env.example`, `deploy/hostinger/operator_console.env.example`, `tests/fences.json` | None | The same. No config sets a value | `tests/unit/test_aroh_operator_passkey_settings.py` (new), and `tests/unit/test_aroh_operator_signin_settings.py` | HIGH (the deploy path) | OPC-PK-2a-ii |
| **OPC-PK-2d** | 7042 | **Aroh half: BUILT, 2026-12-30. Metorite half: OPEN.** `header_up X-Real-IP {remote_host}` on the operator site of both Caddy files. **Not dark:** the next release restarts Caddy | `deploy/hostinger/caddy/Caddyfile`, `deploy/gcp/caddy/Caddyfile.template` | None | None | `tests/unit/test_aroh_operator_site.py` for Aroh, `tests/unit/test_caddy_auth_gate.py` for Metorite, and `caddy validate` on both files | HIGH (the deploy path, an auth line of Caddy) | Metorite half: Vijay's `CADDY-AUTH-APPROVED` line. Aroh half: Vijay approved the merge (answer ee9dc7e3, 2026-12-30). The yes of each owner for the restart on the own box. Answers P-15 and P-16 |
| **OPC-PK-3a** | 7030 | Remove the direct Google token source of AROH-5: its button, the 2 routes, the module, the settings. The Supabase path stays | `OC/app/api/operator/google/`, `OC/lib/googleSignin.ts`, `OC/app/login/page.tsx`, `CC/operator_google.py`, `CC/operator_signin.py`, the 4 deploy files, `deploy/gcp/render_env.sh`, `deploy/gcp/infra.sh` | None | None | PATHS, `tests/unit/test_operator_signin.py` | HIGH (identity, the deploy path) | The check of §13.4: Vijay confirms that the live token source of the Metorite console is not `google`. The flip on Aroh production, and Ishaan's yes |
| **OPC-PK-3b** | Not made | Remove the Supabase path of the operator console: the provider button, the mail form of D71.3, `OPERATOR_SUPABASE_*`, `OPERATOR_SIGNIN_PROVIDER`, `OPERATOR_ALLOW_EMAIL_OTP`, `OPERATOR_DIRECTORY_SIGNIN` | `OC/lib/otp.ts`, `OC/app/login/EmailCodeForm.tsx`, `OC/app/login/callback/`, `CC/operator_signin.py`, `CC/operators.py` | None | None | PATHS | HIGH | The check of §13.4: the setting is on at each box. Vijay's yes for this merge |
| **OPC-PK-4** | 7031 | The docs, a fixed host and a real certificate for the test stack, and the walk there. The mail of the walk uses the Resend key that the box has already: no new key, and no copy of the production key with no clear word of Ishaan (§18.4) | `docs/operator_break_glass.md`, `workbench/operator_console/README.md`, `apps/AGENTS.md`, this file's status, `operator_identity_and_access.md` | None | The flip on the test stack only | The walk of §15.1 | STANDARD for the docs. The flip and the host are owner gates | OPC-PK-2c and OPC-PK-2d |

**The gate label of each slice.** The label says who can build and merge it.

| Slice | Label | Dark | What an agent does |
|---|---|---|---|
| OPC-PK-1a | AGENT-SAFE | No: it touches the live code of the customers | Builds and merges, after the 3 live suites and the 3 fences |
| OPC-PK-1b | AGENT-SAFE | Yes | Builds and merges |
| OPC-PK-2a-i | AGENT-SAFE | Yes | Builds and merges |
| OPC-PK-2a-ii | AGENT-SAFE | Yes | Builds and merges |
| OPC-PK-2b-i and 2b-ii | AGENT-SAFE | Yes. With the setting off, the page is the page of today | Builds and merges. The owner preview gates the flip (D218) |
| OPC-PK-2c | AGENT-SAFE | Yes. It is in the deploy path, and no config sets a value | Builds and merges |
| OPC-PK-2d | OWNER-GATE | No | Builds the branch and stops. Vijay writes the hash line, and each owner approves the restart |
| OPC-PK-3a | OWNER-GATE | No: it removes a way in | Builds the branch and stops, until Ishaan's yes and Vijay's 4 values |
| OPC-PK-3b | OWNER-GATE | No: it removes a way in | Builds the branch and stops. Only Vijay says yes to the merge |
| OPC-PK-4 | AGENT-SAFE for the docs. OWNER-GATE for the host and the flip | The docs change no behaviour | Writes the docs. Asks Ishaan for the host and the flip |

**Sizes.** Small: OPC-PK-1a, OPC-PK-2d, and OPC-PK-4 plus its walk. Medium:
OPC-PK-2a-i, OPC-PK-2a-ii, OPC-PK-2b-ii, OPC-PK-2c and OPC-PK-3a. Large:
OPC-PK-1b and OPC-PK-2b-i.

**Task numbers.** OPC-PK-1a and OPC-PK-1b share task 7028. OPC-PK-2a-i and
OPC-PK-2a-ii share task 7029. OPC-PK-2b has task 7081, OPC-PK-2c has task 7294, and OPC-PK-2d has task 7042.
The orchestrator can give a part its own task. OPC-PK-3b, the flip on production and the demo have no task yet
(§18).

**The model for each slice** follows `next-ticket.md` step 1c. Each HIGH
slice gets the audit, a verifier that is not the builder, and an Opus review.

### 14.1 Done-when for each slice

A number stays with its line. So a line of the second audit takes the next
free number, from 70, in the group of its slice.

**OPC-PK-1a**

1. `email_otp.py` reads the 4 numbers from `acb_common/otp_rules.py`, and defines none.
2. The 3 live suites of the slice row pass with no change of a test, on a real database.
3. `CC/operator_mail.py` has no import of `acb_auth`.
4. The mail sender refuses a host with no TLS, and a recipient that is not one address.
5. No log line of the sender holds the text of the mail.

More, from the second audit:

70. `smtp` refuses a certificate that is not valid: MAIL `test_a_certificate_that_is_not_valid_is_refused`.
71. Port 465 uses TLS from the start. Each other port needs STARTTLS.
72. The greeting name is the domain of the sender address.
73. The mail function takes a config object, and reads no env.
74. `packages/AGENTS.md` names the seam where lines 202 and 203 name the store and the limits.
75. The 3 fences of the slice row pass: the engine seam, the dependency boundary, the record source.
76. `uv run ruff check` passes on each changed Python file.
98. `uv run mypy` gives 0 errors on the 2 new modules.
99. The mypy error count does not rise over `main` for these files: `email_otp.py`, `gateway/routes/email_otp.py`, and the 3 live test files.
100. Each name that moved to the seam has an explicit re-export in `email_otp.py`.
109. OPC-PK-1a owes no case of T25. Those 2 cases need `CC/operator_code.py`, so line 108 of OPC-PK-1b holds them.
101. `MailConfig` refuses white space at an end of a key, a user or a password. It refuses an encoded word, and a field of a wrong type.
102. `send_text_mail` raises only `MailRefused`, `MailSendFailed` or `MailNotConfigured`.
103. The failure log line holds the transport and a safe reason in its message text.
104. The 2 cases of the 30 seconds pass: a slow relay, and a slow Resend answer.
77. A new static fence has its line in `tests/fences.json`, and `scripts/sort_fence_lists.py` sorted the file.

**OPC-PK-1b**

6. With the setting off, routes 1 and 2 answer 404, and the old route works as today.
7. An unknown value, and each missing part of §5.1, answers 503 and names the setting.
8. Route 1 answers 202 with one body for a staff address and for a stranger.
9. A stranger gets no mail. An inactive person and a suspended person get no mail.
10. The 4 cases of T2 pass, for route 1 and for route 2.
11. The sixth try in 10 minutes answers 429 with the correct code, and the code is then useless.
12. A correct code gives a ticket and no session. The ticket opens no route of `MATRIX`.
13. On an empty list, only the bootstrap address gets a mail and a row. On a list with a row, it gets nothing.
14. With the setting on and an empty list, `POST /operators` and the rescue `add` answer 409.
15. With the setting on, the old route answers 403 `signin_moved` to a valid Supabase token. A valid Google token gets the same.
16. The INSERT of a new row opens the window, also with the setting off. A change from not active to `active` opens it. A repeat add and a PATCH with no status change open nothing.
17. A code after the window answers 401. The total limit of 20 closes the window, and it answers 401, never 429.
18. A try with another flow id does not spend the code.
19. One client address meets its own limit before the box limit.
20. `CC/operator_code.py` reads the 4 numbers from the seam, and no file of the Console imports `acb_auth`.
21. Migration A runs two times with no error, and the code of the release before runs on it.
22. Each staff-only record of §7 is there after the answer, and none holds a code or a ticket.
23. A request removes the old rows of the 2 tables.
24. PATHS passes: a box with the setting off keeps a way in.

More, from the second audit:

78. After the total limit, a stranger, a staff row and a passkey person get the same 401.
79. An empty list recovers by off, add, on: CODE `test_an_empty_list_recovers_by_off_add_on`.
80. Route 2 has a client limit of 20 a minute, and a box limit.
81. A try with another flow id, or with none, answers 401 and writes no row. It counts in neither the 5 nor the 20.
82. A change to `suspended` or `deactivated` locks the row, closes the window, and consumes each code and each ticket.
83. The mail send holds no database connection: the case with a pool of 1 passes.
84. The Console reads `X-Operator-Client-IP` only from a loopback peer, and counts an IPv6 address by its /64.
85. The unit file and the release script start the Console with `--host 127.0.0.1`.
86. A `try` row does not count as a send.
105. The config builder converts each env value. The port is a number before `MailConfig` gets it.
106. The first test send proves that Resend accepts a quoted display name in `from`. It stays open until the first real send: line 111 of OPC-PK-4.
107. The file of OPC-PK-1b is in the permitted importers of `operator_mail`, and the fence passes.
108. SEAM has the 2 cases of T25, and both pass: `test_both_planes_read_one_set_of_numbers` and `test_the_console_defines_no_number_of_its_own`.

**OPC-PK-2a-i**

25. A ticket and a correct answer of the authenticator give one passkey row and one session, in one transaction.
26. The first passkey consumes each code, ticket and registration challenge of the person. A second ticket enrols nothing.
27. Route 4 refuses a challenge that another ticket or another session asked for.
28. A person with a passkey signs in through routes 5 and 6, and the record says `passkey`.
29. Each case T13 to T16 and T35 passes, with a software authenticator of the test kit.
30. A person with a passkey gets no mail, and a code does not admit that person.
31. With the setting on, a session with an empty `auth_method` answers 401.
32. `CC/operator_passkey.py` imports `webauthn`, and no primitive of `cryptography`.
33. Migration B runs two times with no error, and the code of the release before runs on it.

More, from the second audit:

87. A session older than 10 minutes adds no passkey. The sixth passkey answers 409.
88. With the setting `on` and a part missing, a session with an empty `auth_method` answers 401. A passkey session stays valid.
89. Route 3 locks the `operator` row first. Each route takes its locks in the order of §3.4.
115. A public key that does not load, or that §11.1 does not permit, gives 401 and no row. A sign-in refuses such a stored key too. PK: `test_a_public_key_that_does_not_load_is_refused`, `test_a_key_that_is_not_es256_or_rs256_is_refused`, `test_a_stored_key_that_is_not_on_the_list_signs_nobody_in`.
116. Five calls of a dead ticket in one minute give one record: PK `test_a_dead_ticket_and_an_old_session_write_one_record_a_minute`.

**OPC-PK-2a-ii**

34. A reset removes each passkey, ends each session, consumes each code, ticket and challenge, and opens the window.
35. A sign-in that races a reset gets no session. The test uses 2 connections.
36. The admin's own row answers 409. An unknown row answers 404. A row that is not active answers 409.
37. A person removes one passkey while one stays. The last one answers 409. The sessions of the removed passkey end.
38. A session older than 10 minutes removes no passkey. The rule for an add is line 87, in OPC-PK-2a-i.
39. A change to `suspended` or `deactivated` also removes each passkey and consumes each challenge. It adds them to the statements of line 82.
40. Only a change from not active to active opens the window of a reactivation.
112. A reactivation ends each session, removes each passkey, and consumes each code, ticket and challenge of the person.
41. Routes 7, 8 and 9 have rows in `MATRIX`, and `tests/unit/test_operator_matrix_coverage.py` passes.
42. The rescue script resets the passkeys of one person, and writes a `breakglass` record.
43. The Staff list shows a person with a live passkey as signed in.
117. With the setting on, each row of `GET /operators` has `passkeys`, a count, and `setup_open_until`, the end of an open window. With it off, or with a word that nobody knows, the row has neither. PK: `test_the_staff_list_shows_the_passkeys_and_the_open_window`.

More, from the second audit:

90. Routes 7 and 8 answer 409 to the shared key.

**OPC-PK-2b-i and OPC-PK-2b-ii**

Lines 44b and 51b are OPC-PK-2b-ii. Line 113 comes with the Reactivate act (task 6977).
Each other line is OPC-PK-2b-i.

44a. A browser with a virtual authenticator starts an empty list with the bootstrap address, and adds a person. That person does §3.2, signs out, and does §3.3.
44b. The same browser does §3.4: a reset by an admin, then §3.2 again.
45. With a ticket, each other page of the console sends the person back to the passkey step.
46. The page script reads no ticket, no flow id and no session token.
47. The app sends `X-Operator-Client-IP` from `X-Real-IP` only.
48. An old tab that gets 403 `signin_moved` shows "Sign-in changed. Load this page again."
49. The passphrase form still works with the setting on.
50. The parity test lists each new file that reads the brand, with its reason.
51. The captures show each sign-in page of §12 in light and dark, and in both brands. Each one has 2 widths: 390 and a desktop. They also show a wrong code, too many tries, a cancel, no passkey support, and "not configured".
51b. The same for Account, and for Team, Staff.
52. With the setting off, the login page is equal to the page of today.

More, from the second audit:

91. `scripts/dev_up.sh` sets each value of §5 for `localhost`, and starts the mail sink. `tests/unit/test_dev_operator_stack.py` passes.
92. The walk reads the code from the mail sink, and from no log line.
93. The app removes an `X-Operator-Client-IP` that a request brings.
110. The app sends no `X-Forwarded-For` to the Console: APP `test_the_app_sends_no_x_forwarded_for_to_the_console`.
113. The dialog of a reactivation says "Only for the same person" (§3.6).
114. Each sign-in page answers with `Content-Security-Policy: frame-ancestors 'none'`, with the setting on: APP `test_the_signin_pages_forbid_a_frame`.

**OPC-PK-2c**

53. Both Aroh templates render each value of §5 from the deploy config. The next release keeps each value.
54. With passkey sign-in on and a part missing, `render_env.sh` keeps the sign-in off and prints one line.
55. `infra.sh` takes a first admin of any domain, and needs no Google part, for a config with passkey sign-in on.
56. Both Hostinger examples name each value of §5.
58. No `.conf` file sets a value.

**OPC-PK-2d**

57. The operator site of both Caddy files sets `X-Real-IP` with `header_up`.

More, from the second audit:

94. `tests/unit/test_caddy_auth_gate.py` passes with Vijay's `CADDY-AUTH-APPROVED` line. No agent wrote that line, and no diff touches `_BASELINE`.
95. `caddy validate` passes on both files.
96. The task holds the yes of each owner for the restart of Caddy on the own box.
97. After the release, the request of §13.2 step 6 shows the real address in the log of the Console.

**OPC-PK-3a**

59. The task holds the 4 live values of each box (§13.4). Vijay confirmed those of the Metorite console.
60. Two admins of Aroh production signed in with a passkey in the last 7 days.
61. The login page has no direct Google button, and `OC/app/api/operator/google/` is gone.
62. `rg OPERATOR_GOOGLE_CLIENT workbench/operator_console deploy` returns nothing.
63. With the setting off and the token source `supabase`, a sign-in works as before the slice.
64. The customer app keeps its Google sign-in: no file under `workbench/control_plane` changes.
65. `pyjwt` stays in the Console's `pyproject.toml` only if another module uses it.

**OPC-PK-4**

66. `docs/operator_break_glass.md` says "passkey" where it said "Google", and holds the reset act of the script.
67. The test stack has a fixed host and a certificate that the browser trusts.
68. The walk of §15.1 passes on the Aroh test stack, and the task holds the captures.
69. The status header of this file and of `operator_identity_and_access.md` say what is built.
111. The first real send of the walk proves line 106: Resend accepts a quoted display name in `from`.

---

## 15. How we check it

### 15.1 The walk on the Aroh test stack

Use real mail addresses and a real device. Do each case in both a desktop
browser and a phone. The stack needs a fixed host and `aroh-tls=acme` first
(§5.3).

| # | Who | Expected |
|---|---|---|
| 1 | The bootstrap address, on an empty staff list | A code arrives. A passkey is set up. In, as admin |
| 2 | An address that an admin added, on a domain that is not `dewin.in` | A code arrives. A passkey is set up. In, with the role of the row |
| 3 | An address with no row | The same page and the same line as case 2. No mail |
| 4 | The person of case 2, on the next day | In with the passkey. No address typed |
| 5 | The person of case 2 asks for a code | The same line. No mail. The Console refuses a typed code |
| 6 | An admin resets the person of case 2, who has an open session | The next press of that person answers 401. A new code works, and asks for a passkey |
| 7 | An admin presses Reset on the own row | Refused |
| 8 | A deactivated person tries a passkey and a code | Both refused, with the same line |
| 9 | A person with the passphrase | In, and the acts read `breakglass` |
| 10 | The person of case 2 adds a second passkey, then removes the first | Both work. The person cannot remove the last one |

After case 2, read Team, Activity. It shows `operator.code_sent`,
`operator.passkey_added` and `operator.signin`, with the address.

### 15.2 The commands

```bash
# The Console half, on a real Postgres (R8). Name the files.
bash scripts/dev_db.sh && eval "$(bash scripts/dev_db.sh --export)"
uv run pytest tests/unit/test_otp_rules_seam.py tests/unit/test_operator_mail.py -q -n 2
uv run pytest tests/unit/test_email_otp_token.py tests/unit/test_auth_sql_asyncpg.py -q -n 2
uv run pytest tests/unit/test_signin_landing_structure.py tests/unit/test_operator_signin_paths.py -q -n 2
uv run pytest tests/unit/test_operator_code_signin_r8.py tests/unit/test_operator_passkey_settings.py -q -n 2
uv run pytest tests/unit/test_operator_passkey_r8.py tests/unit/test_operator_matrix_coverage.py -q -n 2
uv run pytest tests/unit/test_operator_signin.py tests/unit/test_aroh_operator_signin_settings.py -q -n 2

# The fences of OPC-PK-1a, and of OPC-PK-2d.
uv run pytest tests/unit/test_db_engine_seam.py tests/unit/test_console_dependency_boundary.py -q -n 2
uv run pytest tests/unit/test_operator_record_source.py tests/unit/test_caddy_auth_gate.py -q -n 2

# The style and the types, on the changed Python files of the slice. Name each file.
uv run ruff check <each changed .py file>
uv run mypy <each changed .py file>

# A new static fence: add it to tests/fences.json, then sort the lists.
uv run python scripts/sort_fence_lists.py

# The console app.
cd workbench/operator_console && npm run typecheck && npm run test

# The browser walk, with a virtual authenticator, on the local stack. It needs an
# empty staff list, so run `dev_up.sh --down` before a second walk.
bash scripts/dev_up.sh --operator
node workbench/operator_console/e2e/passkey/walk.mjs
```

**The virtual authenticator.** `playwright-core` is in the console app. The
walk opens a CDP session and calls `WebAuthn.enable` and
`WebAuthn.addVirtualAuthenticator`, with user verification on. It needs
Chromium.

---

## 16. What stays an owner gate

Each code slice from OPC-PK-1b to OPC-PK-2c is **AGENT-SAFE**: it ships
dark, and it changes nothing for a person. OPC-PK-1a is **AGENT-SAFE** too,
but it is not dark: it touches the live sign-in of the customers, so its
verify runs the 3 live suites. **OPC-PK-2d is an OWNER-GATE, and it is not
dark.** The table of §14 gives the label of each slice. Each row below is an **OWNER-GATE**. Refuse it
by name, with no yes on the task.

**The dated grant does not cover these rows.** A line of
`.claude/OWNER_GRANTS.md` opens `deploy`, `env-write` and `enforcement-flip`
for other work. Each row here still needs the yes of the named person, on the
task. `work_plan.md` §6, entry "WS-31 / CP-12", holds the same list.

| Step | Gate | Who says yes |
|---|---|---|
| Set a value of §5 on a box | `env-write` | Ishaan for Aroh. Vijay for Metorite |
| Put `OPERATOR_CODE_SECRET` and the mail key in the secret store | `secrets` | The same. A person adds the value, through `scripts/secrets.sh`. The form of the code secret is the output of `openssl rand -hex 32`. A `+`, `/` or `=` in it stops the render. No value in chat |
| Flip `OPERATOR_PASSKEY_SIGNIN` on the Aroh test stack | `enforcement-flip` | Ishaan |
| Flip it on Aroh production | `enforcement-flip` | Ishaan, after the walk of §15.1 |
| Flip it on Metorite production | `enforcement-flip`, and the amendment of D70 and D71 | Vijay only |
| The first mail to a real person from a box | CLAUDE.md §3a rule 3 | The same owner. The flip is that yes |
| Name the first admin, add a person, reset a person | A role write, a staff write | Ishaan for Aroh. Vijay for Metorite |
| Use the shared key or the rescue script on production | G6 | A person only. Never an agent |
| Turn `OPERATOR_PASSPHRASE_FALLBACK` off, and remove the passphrase | OPC-ID-8, R-7 | Ishaan's yes, after 2 admins have passkeys |
| Merge OPC-PK-3a | It removes a way in | Ishaan's yes, after done-whens 59 and 60. Vijay confirms the values of the Metorite console first |
| Merge OPC-PK-3b | It removes the sign-in of the Metorite console of today | Vijay only, after the check of §13.4 |
| A fixed host and `aroh-tls=acme` on the Aroh test stack | `deploy`, a DNS record | Ishaan |
| Merge OPC-PK-2d: a `header_up` line in `deploy/hostinger/caddy/Caddyfile` | `work_plan.md` §6, the Caddy gate (a). The fence is `tests/unit/test_caddy_auth_gate.py` | Vijay only. He writes `CADDY-AUTH-APPROVED <sha256>` in `.claude/OWNER_GRANTS.md` |
| The restart of Caddy with that line, at the next release of a box | `deploy` | Ishaan for Aroh. Vijay for Metorite |
| The request of §13.2 step 6 on a box | `deploy` | The same owner, in the yes for the flip |
| Change `OPERATOR_BOOTSTRAP_EMAIL`, or do off, add, on (§13.3) | `env-write`, a release, G6 | Ishaan for Aroh. Vijay for Metorite |
| A production migration | CLAUDE.md §3a rule 1 | The backup first, then the release applies it |

---

## 17. What this changes in open work

| Task | Slice | State after this plan |
|---|---|---|
| 6968 | OPC-ID-1, the Google flip | **Changed.** The code is on `main`, and it stays. The Google flip on Aroh is dead: it can admit nobody. The flip is now the passkey flip of §13.2. Done-whens 5 and 7 move to §15.1 |
| 6971 | OPC-ID-3, the shape of a record | Unchanged, and on `main`. The records of §7 use its shape |
| 6972 | OPC-ID-4a, the money rows | Unchanged, and on `main` |
| 6975 | OPC-ID-6, the door ticket | **Changed, small.** A ticket binds an `operator_id`, and not a session. So a staff ticket from before a reset or a reactivation does not redeem: `refusal` in `CC/operator_tickets.py` compares it with `setup_opened_at` |
| 6977 | OPC-ID-7 | **Changed.** The subject check and the reset of the Google link are dead (done-whens 43 to 45). The record of a refused sign-in moves to this plan (§7). "Reactivate" and the person's IP stay (done-whens 46 and 47). Parts a, b and c are not built: they are for Google only. Part d is pull request 5326 of another lane. Part e waits for OPC-PK-1b |
| 6978 | OPC-ID-8, the staff secret goes | **Changed.** It comes after the passkey flip and before the super admin flag of task 7017 (§13.2). It owns the change of the fallback rule of `deploy/gcp/infra.sh`. Point 1 of its gate reads "2 admins signed in with a passkey in the last 7 days". Its way back has no Google. It needs Ishaan's yes (R-7). Its gate gets one more point: a person ran the rescue script on `aroh-prod-1` one time |
| 7017 | OPC-ID-9a, `super_admin` | **Changed, small.** Route 9 is a staff write, so only `super_admin` calls it with that flag on. It needs the passkey flip, and not OPC-ID-1. Its flag needs the fallback off, so it comes after OPC-ID-8 (§13.2). Its staff-list lock is lock 2 of §3.4 |
| 7018 | OPC-ID-9b, the scope | **Changed, small.** Each passkey and session row takes the class `self`. Route 9 takes the class of a staff write (§4.3) |
| 7019 | OPC-ID-9c, the screens | **Changed, small.** Team, Staff also shows the passkey state and Reset. Build it after OPC-PK-2b, in the same files |
| 7020 | Demo D | **Changed, small.** The staff of the walk sign in with a passkey |

**DEF-7 of `operator_identity_and_access.md` stays.** It says that the
Console logs the break-glass alert and sends no mail. OPC-PK-1a adds the
mail seam of the Console plane, for the sign-in code only. The alert still
stays in the log.

**Task 7057 (pull request 5322) is a condition of the flip, and it is met.**
It repaired the catalog door for a named session. So staff with a session
can open the plan dialog.

Demo A (task 6970) also changes: Ishaan signs in with a passkey, and not with
Google. Tasks 708, 709 and 712, of the Metorite console, stay with Vijay.

---

## 18. The choices of this plan, and the questions for a person

### 18.1 The choices

The 8 rules left these open. Each choice is the safe one, with its reason. A
person can change one before its slice builds.

| # | The choice | The reason |
|---|---|---|
| C-1 | A correct code gives a set-up ticket, and no session | A ticket is its own kind of token. No route of the console takes it, so a missed check cannot open a page |
| C-2 | The RP ID is the full host of the console, computed from the origin. No setting holds it | A passkey then works on no other host of the domain, and the 2 values cannot differ. A move of the host needs new passkeys |
| C-3 | The Console sends the mail, with `resend` or `smtp` | The code never leaves the program that made it, but to the mail provider |
| C-4 | A code works only in a window of 72 hours after an add or a reset | A row with no passkey is else open to a reader of the mailbox, with no end |
| C-5 | 6 digits, 10 minutes, 3 sends an hour, 5 tries in 10 minutes, one live code | The numbers of the customer's code, from one seam |
| C-6 | Attestation `none` | No list of allowed devices exists. A synced passkey gives no attestation |
| C-7 | At most 5 passkeys for one person | Enough for the devices of one person, and a short list to review |
| C-8 | Only a session of at most 10 minutes adds or removes a passkey | A stolen old session cannot add a passkey of the thief |
| C-9 | A reset, a deactivation and a reactivation remove each passkey | The person proves the address again, in a new window |
| C-10 | Route 5 takes no address, and each passkey is discoverable | The sign-in then shows nobody who is staff |
| C-11 | The limits count each address, and a stranger's row holds a hash only | The limit then shows nobody who is staff, and the table holds no stranger's address |
| C-12 | With the setting on, the old route answers 403 | No token of Google or Supabase goes round the passkey |
| C-13 | A lower counter refuses the sign-in, and removes nothing | A person decides on a reset |
| C-14 | A new spec file, and not a part of `operator_signin_and_record.md` | `work_plan.md` §4 wants one owner for one topic. This topic is new, and the other file has 1,169 lines on the record and the roles |
| C-15 | The rules of the code move to `acb_common`, and the SQL stays in each plane | One set of numbers, and no read of the tenant database from the Console |
| C-16 | The removal of the Supabase path (OPC-PK-3b) waits for Vijay | It is the sign-in of the Metorite console today |
| C-17 | On an empty list, the shared key makes no staff row. Only the bootstrap address makes the first row | R-6 says "nobody else, ever". Question P-9 |
| C-18 | The first limit is on the client address: 10, 20 and 20 calls a minute for routes 1, 2 and 5. The box limit is 300, 600 and 1,200 | A stranger then cannot stop each sign-in with one address |
| C-19 | At most 20 wrong tries in one window | 1 chance in 50,000, and not 1 in 463 |
| C-20 | A try must have the flow id of the send. Another id, or none, counts in no limit of the address | A guess from another browser does not spend the person's code, or the person's tries |
| C-21 | With the setting on, the Console refuses a session of before the flip | A session that Google or Supabase made does not go round the passkey for 12 hours |
| C-22 | The staff-only records come after the answer, on their own connection | The record does not change the time of the answer |
| C-23 | `suspended` acts as `deactivated` | Only `active` admits a person today |
| C-24 | No merged slice removes the way in of a box with the setting off (§13.4) | Production takes `main` at the next slot |
| C-25 | The window of 72 hours is a constant, and not a setting | One less value that a box can set wrong, and no 503 rule for it. Question P-5 can change the number |
| C-26 | The total limit answers 401, and never 429 | A 429 would show that an address has a count that a stranger's address has not |
| C-27 | `_staff_session` reads only the word of the setting | A missing part ends no passkey session, and brings back no session of before the flip |
| C-28 | The Caddy line is its own slice, OPC-PK-2d, with an owner gate | A `header_up` line is an auth line of Caddy, and the release restarts Caddy |
| C-29 | The counts of the client address live in the process | `CC/operator_breakglass.py` does the same, and the Console has one worker and no Redis client |

### 18.2 The questions that only a person can answer

| # | The question | Who |
|---|---|---|
| P-1 | Do D70 and D71 change for the Metorite console too, as D278 says for Aroh? | **Answered for Aroh** by Ishaan (answer 5c963222, 2026-12-28, 23:05 IST): "Yes: D278 amends D70 and D71 for both consoles". **Answered for the Metorite console** by Vijay (answer a2d462ac, 2026-12-29, 01:07 IST): "Yes: D278 amends D70 and D71 for the Metorite console too". Both owners decided D278 |
| P-2 | Which sender address, and which mail account, sends the code on Aroh? The plan needs a Resend domain or a relay | **Ishaan answered the mail account for Aroh** (answer 3453b81c, §18.4): the Resend account that the box uses already. **The sender address is open:** Ishaan |
| P-3 | Does the Aroh test stack have a mail key? The repo cannot say (§18.3) | **Answered in part** (answer 3453b81c, §18.4): no new key. If the test stack has no key, the walk goes to production. That walk needs Ishaan's yes |
| P-4 | Who are the 2 admins of Aroh, and which address is the first? Task 6967 names `vijay.v@dewin.in` and `ishaan.pilar@dewin.in`. They must be 2 different people with 2 devices | Ishaan |
| P-5 | Is 72 hours the right window? The number is a constant of the code (C-25) | Ishaan |
| P-6 | Does a person get a mail when somebody adds or resets a passkey of that person? | Ishaan |
| P-7 | Can the shared key reset passkeys while a super admin exists (D277)? | Ishaan, in OPC-ID-9a |
| P-8 | When does the passphrase go? R-7 needs his yes | Ishaan |
| P-9 | On an empty list, can the shared key add the first person, as a named exception with a `breakglass` record? The plan says no (C-17) | Ishaan |
| P-10 | Can the Aroh test stack get a fixed host and `aroh-tls=acme`? WebAuthn does not run with a certificate warning | Ishaan |
| P-11 | Who can run the rescue script on `aroh-prod-1`? The box gives no SSH today, so the passphrase is the only emergency way | Ishaan |
| P-12 | What are the 4 live values of the Metorite console: the passkey setting, the token source, the mode and the identity flag? OPC-PK-3a needs "not `google`" | Vijay |
| P-13 | Which fixed sender and which mail account send the code on Metorite? | Vijay. Open. Ishaan's answer 3453b81c wants the same system on Metorite, and Vijay owns that box |
| P-14 | Does Vijay approve the new hash of `deploy/hostinger/caddy/Caddyfile`? OPC-PK-2d adds one `header_up` line to the operator site. He writes the `CADDY-AUTH-APPROVED` line | Vijay |
| P-15 | Which DNS mode has `operator.metorite.com`: direct, or a Cloudflare proxy? With a proxy, Caddy sees Cloudflare's address | Vijay |
| P-16 | Which DNS mode has `operator.aroh.si`, and the host of the test stack? | Ishaan |
| P-17 | Does each owner approve the restart of Caddy on the own box, at the release that brings OPC-PK-2d? | Ishaan for Aroh. Vijay for Metorite |
| P-18 | Does a reactivation also reset the passkeys? **Settled for the build, 2026-12-29:** yes (§3.6). The brief of OPC-PK-2a-ii says so, from Ishaan's rule "sessions, codes and passkeys stop at once" | Ishaan can still change it |

### 18.3 What the repo says about mail on the Aroh test stack

- `deploy/gcp/env/workbench.env.local.template` renders `RESEND_API_KEY` from an optional secret, `resend-api-key`. That file is the env of the customer app.
- The prefix of the test stack is `aroh-test` (`deploy/gcp/gcp.conf`). So the secret name there is `aroh-test-resend-api-key`.
- `deploy/gcp/gcp.conf` sets no `AROH_EMAIL_OTP` line. So the mail code of the customer app is off on the test stack by default.
- No template of the Console names a mail key or a sender. The templates of the console app name none.
- No GCP template renders `MAIL_TRANSPORT` or a `MAIL_SMTP_` value.

**The repo cannot say if the secret has a value.** A secret store holds it,
and this plan read no secret store.

### 18.4 Ishaan's answers of 2026-12-28, 23:05 IST

**The mail key (answer 3453b81c, on task 7031).** His words, as written:

```text
I don't think we need to create a separate recent code. RO already uses a
recent code. Let's use the same system for RO's operator console and for
metadata's operator console if it's using some same system. Use the same
thing. Don't use a separate recent new key. I think this is okay, and if
it's not able to proceed without it, let's skip the test key and direct go
to production with the RO's actual recent authentication key that we are
already using
```

**This is a reading of the coordinator, and not his words.** "recent" is
Resend. "RO" is Aroh. "metadata" is Metorite.

**What the reading decides.**

1. No new mail key is made.
2. The operator console sends through the Resend account that the box uses already.
3. OPC-PK-2c renders the secret `resend-api-key` of the box into the env of the Console (§5.4).
4. If the test stack cannot send, the walk can go to Aroh production with the key of that box.

**What stays open.**

- The sender address on Aroh (P-2).
- The same question for the Metorite console (P-13). Vijay owns that box.

**What his words do not give.** They name no commit, no release and no flip.

- A walk on Aroh production needs Ishaan's yes on the exact commit.
- The release of that commit needs his yes.
- The flip of `OPERATOR_PASSKEY_SIGNIN` needs his yes.
- Nobody copies the production key to the test stack with no clear word of Ishaan.

**D70 and D71 (answer 5c963222, on the first copy of P-1).** Ishaan said:
"Yes: D278 amends D70 and D71 for both consoles". That decides it for the
Aroh console.

**Vijay's answer of 2026-12-29, 01:07 IST (answer a2d462ac, on task 7027).**
He said: "Yes: D278 amends D70 and D71 for the Metorite console too". So
both owners decided D278. The owner gates of §16 do not change. To
turn it on at the Metorite console is Vijay's own act.
