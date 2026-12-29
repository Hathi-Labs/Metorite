# The operator console: what to do when nobody can sign in

**Status: written 2026-12-28 (task 6969, OPC-ID-2). Nobody did the walk of §7 yet.**
**Script:** `customer_console/operator_rescue.py`.
**Fence:** `tests/unit/test_operator_breakglass.py`.
**Spec:** `operator_signin_and_record.md` §5.4.

This runbook is for the operator console of both brands. Use it when no admin
can sign in, or when an urgent act cannot wait for the sign-in.

The shared key is `CUSTOMER_CONSOLE_OPERATOR_TOKEN`. It passes each role check,
and it names nobody. So the console makes each use loud.

🔴 **Only a person uses the shared key on production. An agent never does (gate G6).**

## 1. Find your case

| What you see | Go to |
|---|---|
| Google sign-in fails for all people | §3 |
| The last admin left the company | §4 |
| Each super admin left, or lost the account | §4a |
| A wrong setting refuses each person | §5 |
| Google is down, and you must suspend a customer or revoke a key | §6 |

After each case, do §8. It is not optional.

## 2. Before you start

1. Write a comment on the task. Give your name, the time and the reason.
2. Find which box you need.

| Box | Can you run the script there |
|---|---|
| The Metorite box | Yes, in a shell of the user `acb` |
| The Aroh test box | Yes, in a shell of the user `acb` |
| The Aroh production box `aroh-prod-1` | **No.** That box gives no SSH (`docs/gcp_aroh.md` §4c). Use the staff secret and §3 |

⚠️ **The Aroh production box needs a way to run the script before OPC-ID-8.**
OPC-ID-8 removes the staff secret. Do not start it until this row says "Yes".

3. Open a shell on the box as the user `acb`.
4. Put the key into the environment of this shell. These commands do not print it.

```bash
cd /opt/acb/app
export CUSTOMER_CONSOLE_OPERATOR_TOKEN="$(grep '^CUSTOMER_CONSOLE_OPERATOR_TOKEN=' \
  apps/services/customer_console/.env | tail -1 | cut -d= -f2-)"
```

5. Do not type the key in a command. The shell keeps each command in its history.
6. Keep the full path of `uv` in each command. The service unit uses the same
   path, and a shell of `acb` can lack it.
7. Close the shell when you are done. The key goes away with it.

The script asks you to type the target again. It reads the result back. It
prints `done:` only when the change is there. It prints `refused:` and exits
with 2 when it is not.

One case is between the two. "The write was accepted, and the read-back failed"
means that the change is probably there, and the script exits with 3.
An answer that is not from the Console, for example a page of a proxy, does the
same.

1. Copy the line for the task. The script prints it in this case too.
2. Read the state in **Team**, **Staff**, or run the command again.
3. If you run `promote` again, "is `<role>` already" means that the change is there.

⚠️ **"No answer" is not "no".** The write can be there when the answer got
lost. Read the state in the console, or run the command again.

## 3. Google sign-in fails for all people

This case can start only when `OPERATOR_IDENTITY_ENABLED` is on. With the flag
off, the staff secret opens the console, and Google has no part in it.

1. Set `OPERATOR_PASSPHRASE_FALLBACK=1` in the settings of the console app.

   | Brand | Where |
   |---|---|
   | Metorite | `workbench/operator_console/.env.local` on the box. Then restart `acb-operator-console` |
   | Aroh | The deploy config `deploy/gcp/gcp.prod.conf`, or `gcp.conf` for the test stack. Merge it, and release |

2. Select **Sign out** in the console, or open a private window. The console
   takes an old sign-in cookie before the staff secret. If that sign-in is
   over, each call answers 401.
3. Open the console and type the staff secret on the sign-in page.
4. Do the urgent act. Its record says `breakglass`.
5. Remove the setting when Google sign-in works again.

⚠️ **On Aroh, change the deploy config and not the file on the box.** A release
writes the file again, and your change goes away. OPC-ID-1 (task 6968) adds
this setting to the deploy config. Before it merges, the Aroh flag is off.

⚠️ **After OPC-ID-8 the staff secret is gone.** Then do the urgent act with §6.
Nobody signs in until Google is back.

## 4. The last admin left the company

⚠️ If `OPERATOR_SUPER_ADMIN` is on, the script and the staff secret both get 403
for a staff change. Do §4a first.

1. Do §2.
2. Add the new admin.

```bash
/home/acb/.local/bin/uv run python -m customer_console.operator_rescue add \
  --email <address> --role admin --reason "<why>"
```

3. If the script says that the person is deactivated, reactivate that person.

```bash
/home/acb/.local/bin/uv run python -m customer_console.operator_rescue reactivate \
  --email <address> --reason "<why>"
```

4. If the script says that the person has another role, promote that person.

```bash
/home/acb/.local/bin/uv run python -m customer_console.operator_rescue promote \
  --email <address> --role admin --reason "<why>"
```

5. Tell the new admin to sign in with Google. The address must be a staff
   address, or the sign-in refuses it.
6. Tell the new admin to add a second admin, and to deactivate the old one.

On the Aroh production box, sign in with the staff secret as in §3. Then add
the admin in **Team**, **Staff**.

## 4a. Each super admin left, or lost the account

This case can start only when `OPERATOR_SUPER_ADMIN` is on. An admin can sign
in, and each change in **Team**, **Staff** answers "only a super admin changes
the staff list". The shared key changes no staff row at all while the flag is
on, also when the list holds no super admin.

🔴 **The owner of that product decides this. An agent never does it.**

1. Do §2, step 1.
2. Turn the flag off.

   | Brand | How |
   |---|---|
   | Metorite | Remove the value of `OPERATOR_SUPER_ADMIN` in `apps/services/customer_console/.env`. Then restart `acb-customer-console` |
   | Aroh | Set `AROH_OPERATOR_SUPER_ADMIN` to `off` in the deploy config. Merge it, and release |

3. An admin can add and change staff again in **Team**, **Staff**. With no admin,
   do §4.
4. Take the lost row down. An admin cannot do it, and gets 403. Sign in with the
   staff secret as in §3, and deactivate that person in **Team**, **Staff**.
   ⚠️ OPC-ID-8 removes the staff secret, and no command of the script does this
   step. So OPC-ID-8 must add that command.
5. Turn the flag on again only with a new decision of the owner. The first super
   admin must be an active person who signed in before.

**Before the flag goes on**, on each box, do these steps in this order. Spec
§11.3 holds the reasons.

1. Make sure that the passkey sign-in is live, and that two admins have passkeys.
   Make sure that OPC-ID-9c is live too. Before it, no screen offers the role
   `super_admin`, so nobody can do step 5 there.
2. Get the yes to remove the passphrase. Ishaan gives it for Aroh, and the owner
   gives it for Metorite.
3. Turn the passphrase fallback off.
4. Read the list of the admins in **Team**, **Staff**. Compare it with the people
   that you know. Stop if you do not know a name.
5. Turn the flag on. An admin gives the first `super_admin` at once.

🔴 Never turn the fallback off only to get this flag. On `aroh-prod-1` the
passphrase is the only rescue today.

The script of §4 never gives the role `super_admin`. It also cannot reactivate a
deactivated super admin. Add another person as an admin.

The log line `operator.first_super_admin` and the record of the same name show
who gave the role the first time. If you did not expect that line, do this case.

## 5. A wrong setting refuses each person

1. Try to sign in, and read the red text on the login page. The log of
   `acb-customer-console` does not name the setting.

   | The red text | The cause | What to check |
   |---|---|---|
   | It names a setting that starts with `OPERATOR_` | The Console answered 503. A setting is empty, unknown or against another one | The setting in the text |
   | "The customer console is not configured" | The console app has no address of the Console | `CUSTOMER_CONSOLE_URL` of the console app |
   | "You are not on the operator registry" | The Console answered 403 | The next paragraph |
   | "not a platform operator" | The Console answered 401. It did not trust the sign-in token | The table after the next paragraph |

   A 403 names no setting, and the text is the same for each cause. If a person
   who is active in **Team**, **Staff** gets it, check these settings of the Console:

   - `OPERATOR_STAFF_DOMAINS`: it must hold the mail domain of the person.
   - `OPERATOR_GOOGLE_HD`: it must be our Google Workspace domain. For a
     Microsoft directory, check `OPERATOR_ENTRA_TENANT_ID`.
   - `OPERATOR_ADMISSION_MODE`: only the mode `directory`, the default, reads
     the settings above.

   A 401 names no setting too. The Console and the console app each hold a copy
   of these settings, and the two copies must be equal:

   | `OPERATOR_TOKEN_SOURCE` | Compare |
   |---|---|
   | `google` | `OPERATOR_TOKEN_SOURCE` and `OPERATOR_GOOGLE_CLIENT_ID` |
   | `supabase`, or no value | `OPERATOR_TOKEN_SOURCE`, `OPERATOR_SIGNIN_PROVIDER` and `OPERATOR_SUPABASE_URL` |

   If they are equal, check these in this order:

   - With `supabase`: `OPERATOR_SUPABASE_ANON_KEY` of the Console. It must be the
     key of the project in `OPERATOR_SUPABASE_URL`.
   - With `google`: the clock of the box. A clock that is some minutes off
     refuses each token.
   - The network of the box to Google or Supabase. With `supabase`, the Console
     writes the log line `operator.signin_unreachable`. With `google`, it writes
     only `operator.signin_refused`, and that line does not name the cause.

2. Unset `OPERATOR_IDENTITY_ENABLED` where §3 step 1 says. Then release, or
   restart `acb-operator-console`.
3. Sign in with the staff secret.
4. Correct the wrong value. Set the flag again.

⚠️ **After OPC-ID-8, do not unset the flag.** The console app then has no key,
and it locks each person out. Correct the wrong value and release.

## 6. An urgent act while Google is down

1. Do §2.
2. To suspend a customer, use its slug. Its people can still sign in, and they
   lose the features. The data stays.

```bash
/home/acb/.local/bin/uv run python -m customer_console.operator_rescue suspend \
  --org <slug> --reason "<why>"
```

3. To revoke an API key of a customer, use the prefix. Never give the whole key.

```bash
/home/acb/.local/bin/uv run python -m customer_console.operator_rescue revoke-key \
  --org <slug> --prefix cc_live_<prefix> --reason "<why>"
```

The script cannot resume a customer. Do that in the console, when a person can
sign in again.

## 7. The walk on the test stack

One person does each case on the test stack, one time. Then that person writes
the date and the task here. Until then, done-when 13 of the spec is open.

| Case | Who | When | Task |
|---|---|---|---|
| §3 Google sign-in fails | | | |
| §4 The last admin left | | | |
| §5 A wrong setting | | | |
| §6 An urgent act | | | |

## 8. After each use

1. Write on the task who used the key, when, and why. The script prints a line
   that you can copy. The record of an `add` holds no reason, so there this line
   is the only one.
2. Open **Team**, **Activity**. Read each row of the shared key, and find each one
   that you did not make.
3. Change the shared key. This is gate G7.

   | Brand | How |
   |---|---|
   | Metorite | Put the same new value in `apps/services/customer_console/.env` and in `workbench/operator_console/.env.local`. Restart `acb-customer-console`, then `acb-operator-console` |
   | Aroh | Ishaan adds a new version of the secret `cc-operator-token`, with the prefix of the stack. Then release a new commit |

4. Find each script that used the old key, and give it the new one.

## 9. What the alarm does

| Event | The record in Activity | The log line of `acb-customer-console` |
|---|---|---|
| Somebody used the shared key | `operator.breakglass`, at most one in a minute for each route | `operator.breakglass <method> <route>`, for each use |
| The sixth wrong key in a minute | `operator.key_limited`, at most one in a minute | `operator.key_limited <method> <route>` |

- Activity hides the `operator.breakglass` rows. Choose the act **Used the
  emergency key** to see them. The rows of the acts themselves always show.
- A person who signed in by name sees a red line in Activity. It counts the
  uses of the last 7 days. A person on the shared key does not see it. The line
  goes away while a customer filter is on.
- A route is a method and a path. So a read and a write of one path make two
  records.

**The limit on wrong keys.** The sixth wrong key in a minute answers 429. The
limit is one for the whole box, not one for each person. The Console listens on
127.0.0.1 only, so each call has the same address.

**A wrong staff secret** has the same limit in the console app: the sixth in a
minute answers 429. The app has no database, so it writes a log line only. Read
the log of `acb-operator-console`:

- `operator.staff_secret_refused`: one for each wrong secret.
- `operator.staff_secret_limited`: one for each wrong secret over the limit.
- `operator.staff_cookie_refused count=<n>`: wrong secrets in the cookie. It
  comes for the 1st, the 10th, the 100th and so on in a minute. A small number is
  an old cookie after a change of the secret. A large number is a guess.

A correct staff secret always passes. So the limit is an alarm and not a wall,
and the secret must be long and random.

A key of another class, such as `cc_live_` or `cc_depl_`, does not count. It
answers 401. So a box with a wrong setting does not raise this alarm. If the
shared key itself starts that way, a wrong key with the same start counts.

**A correct key always passes.** The Console compares the key before it looks at
the limit. So a person who guesses cannot stop you.
