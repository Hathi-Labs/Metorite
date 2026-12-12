# wa_group_trial: the listen-only WhatsApp group service

> **Superseded wire.** D272 (2026-12-12) makes this service hold one device for each org. `project-docs/specs/team_chats.md` §7.12 and `contract/v2/` own the wire of version 2. The text below describes version 1 until TC-WA-2 rewrites it. Nothing runs version 1.

This service sits in the WhatsApp groups of one company number. It gives each group message to the gateway, and it sends nothing.

It uses whatsmeow, an unofficial WhatsApp client. D241.15 allows it as one bounded internal trial of Hathi Labs. **Never run it for a customer.** The rules are TR1 to TR10 in `project-docs/specs/front_office_apps.md` §2.7. The slice is FO-70a (task 4484).

Nothing here is a copy of `apps/services/whatsapp_bridge`. FO-70d deletes that bridge.

## The wire contract

FO-71a (task 4485) builds the other side from this section. It gives each message to `ingest_messages` (`gateway/team_channels/ingest.py`), the one writer of `team_channel_messages`, with the source `trial`. The service keeps no second store of messages, and it has no read rule of its own. The readers of a group are on its record in the gateway (D271).

The body is one of two kinds. Three files hold them:

- `contract/ingest.schema.json` is the schema of both.
- `contract/example.json` is one batch with a new message, an edit and a delete.
- `contract/gap.example.json` holds two gaps: a time away, and a message that did not decrypt.

A **gap** says that the record may miss messages there (a hole). It is a claim of the service, so show it as "may be missing":

| `reason` | When | `group_id` | `message_id` |
|---|---|---|---|
| `offline` | The service was away from WhatsApp for 5 minutes or more, or it was stopped. A shorter time is no hole, because WhatsApp keeps the messages | absent: every group | empty |
| `undecryptable` | One message of the group did not decrypt | the group | the id of that message |

A message with the same id may come later, when the sender sends it again. Then the hole of that message is closed.

No gap goes for a message that WhatsApp never sends to a linked device: a view-once message and a message that the sender dropped. A reaction and a vote give none either. A group that the service does not read gives none.

The state file keeps the start of a time away until the gateway takes its gap. So a restart does not lose the hole.

The request is `POST {WA_GROUP_TRIAL_GATEWAY}/internal/team-chats/ingest`.

| Header | Value |
|---|---|
| `Content-Type` | `application/json` |
| `X-Metorite-Time` | The time of the request, in seconds since 1970 |
| `X-Metorite-Signature` | `sha256=` and the hex of an HMAC-SHA256 |

The HMAC runs over the time, one dot and the raw bytes of the body. Its key is `WA_GROUP_TRIAL_SECRET`, as UTF-8 text. Check the raw bytes, and never a body that you parsed and wrote again. Use this example in a test:

```text
secret     example-example-example-example-
time       1765432100
body       {"group_id":"120363000000000001@g.us","messages":[]}
signature  sha256=866290b8ac49a9acf97bba5b2e58fc7dfc2180d0536146bcc1982b6e5e30b793
```

The example shows the signature only. A real batch holds one message or more. The body names no organization, because the gateway knows which one (TR1).

**The gateway signs its answer too.** A 2xx and a 404 let WhatsApp forget the message, so the service takes them only with the header `X-Metorite-Answer`. Its value is `sha256=` and the hex of an HMAC-SHA256, with the same key, over this text:

```text
answer.<the status, such as 200>.<the X-Metorite-Signature of the request>
```

The signature of the request names its time and its body, so an old answer does not fit a new request. Another process on the port cannot make the service drop a message.

| Answer | What the service does |
|---|---|
| 2xx, signed | The gateway has the message. The service acknowledges it to WhatsApp |
| 404, signed | The door is off, or no admin linked the group. The service drops the message and acknowledges it |
| Each other answer, an answer with no good signature, or no answer | The service keeps the message and acknowledges nothing. It leaves WhatsApp and tries again |

The other side must know six things:

1. **A message may come twice.** The same `id` adds nothing the second time.
2. **One refusal stops the line.** A 400 or a 422 holds each message behind it. So answer 2xx for a message that you do not want, and count it.
3. **Check who edits.** Apply an edit only when its sender is the sender of the target. Anybody in the group can name any target.
4. **Check who deletes.** Apply a delete from the sender of the target, or one with `by_admin` true. The service sets `by_admin` only when the sender is on the list of the group admins that WhatsApp gives. It never trusts the mark in the message.
5. **One person has two ids.** A sender shows as a LID in one message and as a phone in the next.
6. **Trust no field.** Other people wrote each text. Never log a body, a name, a phone or a group id.

The service signs each new try with a new time.

## What it keeps and what it drops

It keeps the text of a group message, a caption, the question of a poll, an edit and a delete. A file and a voice note come as a message with no file.

It drops the rest, and keeps a count of each:

- A 1:1 chat, a status, a channel and the old messages.
- A reaction, a vote, a view-once message and a message with a timer.
- Its own messages, and a message that did not decrypt.
- A sticker, a place, a contact and each other kind.

It stops a group that has Advanced Chat Privacy on. One member can turn that on, so the owner can read the group again with `resume`. A delete always passes, because it only takes text away. It passes in a stopped group, in a group with a timer, and from the phone of the SIM.

It drops a message whose id is empty after the clean of the text, and counts it as `bad_id`. The gateway refuses such a message, and one refusal holds each message behind it.

## The settings

The service reads four settings. A missing or unsafe value stops the start.

| Name | Value |
|---|---|
| `WA_GROUP_TRIAL_GATEWAY` | `http://127.0.0.1:8080`. Only a loopback address starts |
| `WA_GROUP_TRIAL_SECRET` | 32 characters or more. The gateway holds the same one |
| `WA_GROUP_TRIAL_KEY_FILE` | The file with the key of the session store, from `openssl rand -hex 64` |
| `WA_GROUP_TRIAL_STATE_DIR` | The state folder. The default is `/var/lib/acb-wa-group-trial` |

## The commands

| Command | What it does |
|---|---|
| `wa_group_trial pair` | Shows a QR code on the screen |
| `wa_group_trial groups` | Lists the groups on the screen, and stores nothing |
| `wa_group_trial run` | Listens |
| `wa_group_trial resume <group id>` | Reads a stopped group again, after the next start. It keeps the pairing |

| Exit code | Meaning |
|---|---|
| 0 | The service stopped on request |
| 1 | A failure. systemd starts it again, five times in one hour at most |
| 77 | WhatsApp ended the link: a logout, a ban or an old client. systemd does not start it again |
| 78 | A missing or unsafe setting, or no paired device. systemd does not start it again |

Stop the unit before you use `pair` or `groups`. Only one copy runs at a time.

The state folder holds two files:

- `session.db` is the encrypted session store. whatsmeow also keeps the names and the phones of the people in the groups there.
- `state.json` holds the connection, its last time, the counts and the last error code. It holds no text, no name, no phone and no group id. The next start reads its last time, and reports the time between as a gap.

The unit sets `MemorySwapMax=0` and `LimitCORE=0`. The keys sit in the memory of the process, and no key protects swap or a core file.

## The first start

Each step here is an owner act (TR10). The unit is `deploy/hostinger/acb-wa-group-trial.service`. A deploy copies the unit file to the box, and nothing starts it. `deploy/hostinger/wa_group_trial.sh` holds the commands. Run each one on the production box, in the checkout, with sudo.

Before you start, these must be true:

- The company SIM was in normal use for one to two weeks (TR8).
- FO-71a is live, so the gateway has the door.
- You have a computer with a screen. The phone of the SIM scans a code on that screen.

| Step | Command | What it does |
|---|---|---|
| 1 | `sudo bash deploy/hostinger/wa_group_trial.sh pair` | Builds the binary, makes the user, the key and the env file, and shows a QR code. On the phone: Linked devices, Link a device |
| 2 | `sudo bash deploy/hostinger/wa_group_trial.sh groups` | Lists the groups on the screen |
| 3 | Set `WA_GROUP_TRIAL_ORG` in the app env, and add the org to `TEAM_CHATS_ORGS` | Opens the door (TR1). The install puts the line there, empty |
| 4 | `sudo bash deploy/hostinger/wa_group_trial.sh start` | Starts the service. It refuses with no pairing, or with the door closed |

`stop` stops it, and `status` shows its counts. After a new release, run `install`, then `stop` and `start`.

The install writes the secret in two places: `/etc/acb-wa-group-trial/env` and the app env. The app env gets `WA_GROUP_TRIAL_ORG` empty, so the door stays closed. The service never reads the app env (TR9).

To end the trial, unlink the device on the phone, stop the service, and delete the state folder.

## What only a real SIM can prove

The code marks these points LIVE. No test can prove them without a SIM.

- WhatsApp sends a message again after a new connect, when nobody acknowledged it.
- Which field shows Advanced Chat Privacy, and if each message carries it.
- What a secret edit of a newer client holds inside.
- If the pairing asks for a passkey. The command then ends with an error.
- How often a group message carries the phone of a sender who shows as a LID.
- If the list of the groups gives the LID of each admin, so that `by_admin` finds an admin who shows as a LID.
- If a delete that an admin makes on the phone of the SIM comes to the service as our own message.

## The tests

```bash
docker run --rm -v "$PWD:/src" -w /src golang:1.26 sh -c 'go vet ./... && go test ./...'
```

pr-check runs them when a file of this folder changes. `tests/unit/test_wa_trial_isolation.py` holds the rules of TR3. It reads the files that `sources.txt` names.

`ack_test.go` is the proof of the acknowledgement. It runs the real whatsmeow client on a real encrypted message.

## Third-party modules

| Module | Version | Licence |
|---|---|---|
| `go.mau.fi/whatsmeow` | commit `c9d56b97bb4c`, 2026-12-09 | MPL-2.0 |
| `go.mau.fi/libsignal` | v0.2.3 | **GPL-3.0** |
| `go.mau.fi/util` | v0.11.1 | MPL-2.0 |
| `github.com/ncruces/go-sqlite3` | v0.38.2 | MIT |
| `github.com/ncruces/go-sqlite3-wasm/v6` | v6.7.35401 | MIT-0 |
| `github.com/skip2/go-qrcode` | 2020-06-17 | MIT |
| `google.golang.org/protobuf` | v1.36.12 | BSD-3-Clause |

whatsmeow brings the rest, and `go.mod` pins each version. MIT: `argo-go`, `orderedmap`, `go-colorable`, `go-isatty`, `zerolog`, `gqlparser` and `julianday`. BSD-3-Clause: `edwards25519`, `uuid` and `golang.org/x`. ISC: `coder/websocket`. Apache-2.0: `goid`.

⚠️ **The GPL.** whatsmeow needs `libsignal`, and `log.go` names it too. So the binary holds GPL-3.0 code. We build it on our own box and run it there, and we give the binary to nobody. Keep it so. Never ship the binary to a customer, and never put it in an image that leaves our boxes.

The two `ncruces` modules must match. With a wrong pair, the first query panics and each test of the store fails. Change both together.

The session store is AES-256-XTS of `golang.org/x/crypto`, through the `xts` file system of `go-sqlite3`. It hides the content. It does not prove that nobody changed the file.
