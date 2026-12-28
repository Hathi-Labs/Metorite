# Sign-in with a code and a passkey for the operator console: the intent page (2026-12)

<!-- ste-tier: strict -->

This is the intent page of the passkey sign-in of the operator console (D265).
It is a research record (see `../README.md`), so it owns no work and no status.
`specs/operator_passkey_signin.md` owns the work. Metorite holds the state,
under tasks 7027 to 7031 and epic 2253 (D118).

## What a person gets

| Person | What they get |
|---|---|
| A new person of the staff, with any mail address | Types the address and gets a code of 6 digits. Types the code, and sets up a passkey one time. The console opens |
| A person of the staff who comes back | Presses **Sign in with a passkey**, and approves with a finger, a face or a PIN. No address and no password |
| A person who lost the device | Tells another admin. That admin presses Reset in Team, Staff. A new code then lets the person set up a new passkey |
| An admin | Adds a person with an address and a role. Sees on each row if the person has a passkey. Resets a person, with a reason |
| The first admin of a new console | The one address of the box setting starts, with a code and then a passkey. Nobody else can |
| A stranger who types an address | Sees the same line as the staff, in the same time. Learns nothing about who is staff, and gets no mail |
| The company, when a person leaves | One deactivation stops the sessions, the codes and the passkeys of that person at once |
| A manager who reads Team, Activity | Sees each code sent, each sign-in, each refusal and each change of a passkey, with the name |

## What Ishaan said

From chat, 2026-12-28:

```text
yes, build the email code and passkey sign-in let's build everything that's
required for this. Same on Metorite and Aroh.
```

He also said: no Google sign-in on the operator console, and no rule that
limits the staff to Dewin. A person that an admin puts in Staff can sign in,
with any mail domain.

**Who decided what.** Ishaan decided this for the Aroh console (D278). Vijay
decided the change of D70 and D71 for the Metorite console on 2026-12-29, on
task 7027.

## Why

- The mail of `dewin.in` is on Microsoft 365, and not on Google Workspace.
- So a Google token of an Aroh address has no `hd` claim, and the Google sign-in refuses each person.
- A walk on the Aroh test stack on 2026-12-28 gave 2 answers 403. Only `registry` mode let the first admin in.
- One shared passphrase opens the Aroh console today, and the record names nobody.

## What must stay true

1. A mailbox alone admits nobody who has a passkey.
2. No page shows who is staff.
3. A person gets no page of the console before the first passkey.
4. Nobody resets the own passkeys.
5. One code path serves both brands. A brand gives settings only.
6. The shared passphrase stays as the emergency way in, until Ishaan says that it goes.

## The ladder

| Rung | The demo on production |
|---|---|
| P, a person signs in with a passkey | Ishaan signs in to `operator.aroh.si` with a passkey. He adds one person with an address of another domain. That person sets up a passkey, and Activity shows both names |

The rung closes only after that walk, with real addresses and real devices.
The flip that it needs is a dated task of its own (D265, rule C).

## The files

| File | What it is |
|---|---|
| `README.md` | This page |

The facts on the two WebAuthn libraries are in the spec, §11, with what a
search confirmed and what it did not.
