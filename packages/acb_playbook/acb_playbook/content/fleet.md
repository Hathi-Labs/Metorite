---
slug: fleet
version: 1
title: Run your machines and accounts
summary: Connect a machine, start and wake the lanes, switch an account and prove it.
audience: both
---

# Run your machines and accounts

A **machine** runs your coding agents. A **lane** is one agent session on a machine. An **account** is one provider login that a machine holds. The **orchestrator** is the agent or person that runs the lanes. It holds the reach to each machine. Metorite holds no login and switches no account.

## Connect a machine

1. A person installs the coding agent on the machine and signs in there.
2. A person mints a machine token in Metorite, and puts it on that machine only.
3. Install the health reporter and the lane keeper. Check that the machine shows in Metorite.
4. Give the orchestrator a key that the machine accepts for the status, switch and wake commands only.

## Start and wake the lanes

1. Give each lane one name. Send that name and the machine name with each claim.
2. Start each lane with one task and a brief.
3. Wake a stopped lane only after its cause is gone.

## Switch an account and prove it

These steps need a switch command on the machine. This page calls it `hub`. A reader with no switch command skips the switch steps.

1. Read the machine with `hub status --json`. Find the cause: a usage limit, no credits or no sign-in.
2. For no sign-in, ask a person to sign in. Do not try to sign in.
3. Pick an account that is already signed in on that machine and has room. Prefer an account that no other machine uses now.
4. Switch with `hub switch <account>`.
5. Prove it with `hub verify`. It makes one test call. If it fails, switch back and tell the person.
6. Wake the lanes. Record the switch on your run, with masked names only.

## Secrets

Never copy a token, a key or a login file off the machine. Never print one. Never write an email address of an account in a record. Use the masked name.

## Which topology

Start with one agent (`patterns/one-agent-first`). When code needs a check, use `creator_critic`, also named maker-checker (`patterns/topologies`). The agent that verifies is never the agent that built.
